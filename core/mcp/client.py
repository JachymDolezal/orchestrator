"""MCP client — multi-server support with per-URL caching."""

import json
import logging

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from config import Settings
from core.auth.roles import is_admin_role
from core.mcp import identity
from models.tool_policy import ANY_ROLE

log = logging.getLogger(__name__)


def root_cause(e: BaseException) -> BaseException:
    """The real error inside anyio's wrapping. The MCP transport raises
    ExceptionGroups whose own message is only "unhandled errors in a TaskGroup
    (1 sub-exception)", which tells neither the operator nor the model what
    went wrong."""
    while isinstance(e, BaseExceptionGroup) and len(e.exceptions) == 1:
        e = e.exceptions[0]
    return e


class MCPClient:

    def __init__(self):

        self.settings = Settings()

        # this should be somewhere else I guess
        self._POLICY_MARKER = "::policy::"
        self._VALID_RISK = {"low", "medium", "high"}
        self._DEFAULT_POLICY = {"risk": "medium"}

        # Per-URL caches. Keys are MCP server base URLs.
        self._tools_cache: dict[str, list[dict]] = {}
        self._policy_cache: dict[str, dict[str, dict]] = {}  # mcp_url → {tool_name: policy}
        self._tool_origin: dict[str, str] = {}  # tool_name → mcp_url it came from



    def _parse_tool_description(self, raw: str) -> tuple[str, dict]:
        """
        Split a tool description into (llm_visible_description, policy_dict).

        Tools embed their policy inline — this is the *only* role-related config
        that lives in MCP server code (see docs/security-requirements.md §3.5/§3.6):

            Does the useful thing.

            ::policy::{"risk":"high"}

        The ::policy:: line is stripped so the LLM only sees the human description.

        risk: low | medium | high — the tier the tool's author declares. A
          missing marker, malformed JSON or an unknown value means "medium".
          An administrator can raise it (effective_risk), never the author
          lower it below the admin's.
        Who may use the tool and who approves it is never taken from here:
        both are set by an administrator in the policy store (R8). Keys such
        as the old `restricted` or `approver_role` are kept in the dict for
        display only and grant nothing.
        """
        if self._POLICY_MARKER not in raw:
            return raw.strip(), dict(self._DEFAULT_POLICY)

        parts = raw.split(self._POLICY_MARKER, 1)
        description = parts[0].strip()
        policy_raw = parts[1].strip().splitlines()[0].strip()

        try:
            # TODO: handle serialization issues
            policy = json.loads(policy_raw)
            if not isinstance(policy, dict):
                raise ValueError("policy must be a JSON object")
        except (json.JSONDecodeError, ValueError):
            policy = {}

        if policy.get("risk") not in self._VALID_RISK:
            policy["risk"] = "medium"

        return description, policy


    async def _fetch_tools_from_url(self, mcp_url: str) -> tuple[list[dict], dict[str, dict]]:
        """Fetch and parse tools from a single MCP server URL. Returns (tools, policy_map)."""
        async with streamablehttp_client(f"{mcp_url}/mcp") as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                result = await session.list_tools()

        policy_map: dict[str, dict] = {}
        llm_tools: list[dict] = []

        for t in result.tools:
            description, policy = self._parse_tool_description(t.description or "")
            policy_map[t.name] = policy
            llm_tools.append({
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": description,
                    "parameters": t.inputSchema,
                },
            })

        return llm_tools, policy_map


    def _server_urls(self, mcp_urls: list[str] | None) -> list[str]:
        """The agent's own servers, else the default MCP_SERVER_URL, else none
        (MCP_SERVER_URL empty — the agent simply has no tools)."""
        if mcp_urls:
            return list(mcp_urls)
        return [self.settings.MCP_SERVER_URL] if self.settings.MCP_SERVER_URL else []


    async def refresh_known_servers(self, store):
        """
        Refreshes the cache of all servers registered in the agents
        """
        agents = await store.list_agents()
        for agent in agents:
            await self.list_tools(self._server_urls(agent.mcp_servers))



    async def list_tools(
        self,
        mcp_urls: list[str] | None = None,
        roles: list[str] | None = None,
        store=None,
    ) -> tuple[list[dict], dict[str, str]]:
        """
        Fetch the tool manifest from one or more MCP servers.

        mcp_urls: list of server base URLs. Falls back to settings.MCP_SERVER_URL when empty/None,
        and to no servers at all when that is empty too.
        Results are cached per URL. Returns merged (OpenAI-format tools, risk_map).
        An unreachable server is logged and skipped (not cached, so it is retried
        on the next call): it costs that server's tools, not the whole turn.

        roles/store: when both are given, the returned tool list is filtered to
        what `roles` may actually call (see is_tool_allowed) — this is the
        "don't even show the LLM a tool it can't use" half of §3.7's two-place
        enforcement; core/engine/tools.py::handle_tool re-checks at execution
        time regardless. Callers driving a real LLM turn must always pass both;
        omitting them returns the unfiltered manifest (e.g. admin tooling that
        wants the full list).
        """
        urls = self._server_urls(mcp_urls)

        merged_tools: list[dict] = []
        merged_risk: dict[str, str] = {}

        for url in urls:
            if url not in self._tools_cache:
                try:
                    tools, policy_map = await self._fetch_tools_from_url(url)
                except Exception as e:
                    log.warning("MCP server %s unreachable, skipping its tools: %r", url, root_cause(e))
                    continue
                self._tools_cache[url] = tools
                self._policy_cache[url] = policy_map

            for tool in self._tools_cache[url]:
                tool_name = tool["function"]["name"]
                self._tool_origin[tool_name] = url

            merged_tools.extend(self._tools_cache[url])
            for name, policy in self._policy_cache[url].items():
                merged_risk[name] = policy["risk"]

        if roles is None or store is None:
            return merged_tools, merged_risk

        allowed_tools = [
            tool for tool in merged_tools
            if await self.is_tool_allowed(tool["function"]["name"], roles, store)
        ]
        return allowed_tools, merged_risk


    async def is_tool_allowed(self, tool_name: str, roles: list[str], store) -> bool:
        """
        True if any of `roles` may call this tool. Admins always pass. Anyone
        else needs the administrator's policy entry (store.get_tool_role_policy)
        to list one of their roles, or "*" for any signed-in user. No entry
        means default-deny: a tool server cannot open its own tool (S4).
        See docs/security-requirements.md §3.6/§3.7.
        """
        if is_admin_role(roles):
            return True

        if self.get_tool_policy(tool_name) is None:
            return False

        record = await store.get_tool_role_policy(tool_name)
        if record is None:
            return False
        return ANY_ROLE in record.allowed_roles or bool(set(record.allowed_roles) & set(roles))


    async def resolve_tool_policy(self, tool_name : str, store) -> dict | None:
        """
        Handles the tool policy with refresh of cache if not found in the first fetch
        """
        declared = self.get_tool_policy(tool_name)

        if declared is None:
            await self.refresh_known_servers(store)
            return self.get_tool_policy(tool_name)

        return declared

    def get_tool_policy(self, tool_name: str) -> dict | None:
        """
        Return the full policy dict for a tool.
        """
        origin = self._tool_origin.get(tool_name)
        if origin is None:
            return None
        return self._policy_cache.get(origin, {}).get(tool_name, None)


    async def _tool_server(self, name: str, mcp_urls: list[str] | None) -> str:
        """The MCP server that serves tool `name`: the one its listing came
        from (`_tool_origin`), re-listing the session's servers once if it is
        not known yet (e.g. after a restart).

        With `mcp_urls` given (the session's servers), the tool must come from
        one of them, so a session can never call a same-named tool on another
        agent's server. Without it (resuming an approval), the recorded origin
        is used as-is.
        """
        allowed = self._server_urls(mcp_urls) if mcp_urls is not None else None
        origin = self._tool_origin.get(name)
        if origin is None and allowed:
            await self.list_tools(allowed)
            origin = self._tool_origin.get(name)
        if origin is None:
            raise LookupError(f"no MCP server provides tool '{name}'")
        if allowed is not None and origin not in allowed:
            raise PermissionError(f"tool '{name}' is not served by this session's MCP servers")
        return origin

    async def call_tool(
        self,
        name: str,
        args: dict,
        mcp_urls: list[str] | None = None,
        user_id: str | None = None,
        roles: list[str] | None = None,
    ) -> str:
        """Execute a tool on the MCP server that serves it and return its string result.

        mcp_urls: the session's MCP servers (its agent's, else the default) —
        the tool must come from one of them. The server is resolved per tool
        (see _tool_server), never by joining the list into a URL.

        user_id/roles: the ORIGINAL requesting user (not an approver, if this
        call is resuming after an escalation) — forwarded as a signed identity
        assertion (§3.9) so the MCP server can apply its own object-level
        scoping. Every real call site should pass these; omitting them sends no
        identity header at all rather than an unsigned one.
        """
        mcp_url = await self._tool_server(name, mcp_urls)

        headers = None
        if user_id is not None:
            headers = {identity.IDENTITY_HEADER: identity.mint_identity_assertion(user_id, roles or [])}

        async with streamablehttp_client(f"{mcp_url}/mcp", headers=headers) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                result = await session.call_tool(name, args)

        text_parts = [c.text for c in result.content if hasattr(c, "text")]
        return " ".join(text_parts) if text_parts else str(result.content)


    def invalidate_cache(self, mcp_urls: list[str] | None = None) -> None:
        """
        Clear tool caches.
        mcp_urls=None clears everything; otherwise clears only the specified URLs.
        """
        if mcp_urls is None:
            self._tools_cache.clear()
            self._policy_cache.clear()
        else:
            for url in mcp_urls:
                if url in self._tools_cache:
                    # Remove routing entries that pointed to this URL
                    stale = [name for name, origin in self._tool_origin.items() if origin == url]
                    for name in stale:
                        self._tool_origin.pop(name, None)
                    self._tools_cache.pop(url, None)
                    self._policy_cache.pop(url, None)


# The process-wide client. Its caches (tools, policies, tool origins) must be
# shared by every caller — the engine lists tools, the tool handler resolves
# their policy and origin, the reload route invalidates — so callers import this
# instance rather than constructing their own.
mcp_client = MCPClient()
