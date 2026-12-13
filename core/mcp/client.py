"""MCP client — multi-server support with per-URL caching."""

import json
import logging

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from config import Settings, get_settings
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

    def __init__(self, settings: Settings):

        self.settings = settings

        # this should be somewhere else I guess
        self._POLICY_MARKER = "::policy::"
        self._VALID_RISK = {"low", "medium", "high"}
        self._DEFAULT_POLICY = {"risk": "high"}

        # Per-URL caches. Keys are MCP server base URLs.
        self._tools_cache: dict[str, list[dict]] = {}
        self._policy_cache: dict[str, dict[str, dict]] = {}  # mcp_url → {tool_name: policy}
        # A tool is (server, name), never a name alone: two servers may offer
        # tools of the same name, and each is routed and governed on its own.



    def _parse_tool_description(self, raw: str) -> tuple[str, dict]:
        """
        Split a tool description into (llm_visible_description, policy_dict).

        Tools embed their policy inline — this is the *only* role-related config
        that lives in MCP server code (see docs/security-requirements.md §3.5/§3.6):

            Does the useful thing.

            ::policy::{"risk":"high"}

        The ::policy:: line is stripped so the LLM only sees the human description.

        risk: low | medium | high — the tier the tool's author declares. A
          missing marker, malformed JSON or an unknown value means "high": a
          tool that does not say how risky it is needs an approver (R2).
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
            policy["risk"] = "high"

        return description, policy


    async def _fetch_tools_from_url(self, mcp_url: str) -> tuple[list[dict], dict[str, dict]]:
        """Fetch and parse tools from a single MCP server URL. Returns (tools, policy_map)."""
        # A listing carries an identity too (no user, no roles), so a server
        # can refuse every request that is not the orchestrator's.
        headers = {identity.IDENTITY_HEADER: identity.mint_identity_assertion(identity.LISTING_SUBJECT, [], mcp_url)}
        async with streamablehttp_client(f"{mcp_url}/mcp", headers=headers) as (read, write, _):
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

        A name offered by two of these servers is taken from the first one in
        the list (the order the agent names its servers), the same server
        tool_server() routes it to; the model must see each name once.

        roles/store: when both are given, the returned tool list is filtered to
        what `roles` may actually call (see is_tool_allowed) — this is the
        "don't even show the LLM a tool it can't use" half of §3.7's two-place
        enforcement; core/engine/tools.py::handle_tool re-checks at execution
        time regardless. Callers driving a real LLM turn must always pass both;
        omitting them returns the unfiltered manifest (e.g. admin tooling that
        wants the full list).
        """
        urls = self._server_urls(mcp_urls)

        merged: list[tuple[str, dict]] = []   # (server, tool)
        merged_risk: dict[str, str] = {}

        for url in urls:
            if not await self._ensure_listed(url):
                continue
            for tool in self._tools_cache[url]:
                name = tool["function"]["name"]
                if name in merged_risk:
                    log.warning("tool %s is offered by more than one of %s; using the first", name, urls)
                    continue
                merged.append((url, tool))
                merged_risk[name] = self._policy_cache[url].get(name, self._DEFAULT_POLICY)["risk"]

        if roles is None or store is None:
            return [tool for _, tool in merged], merged_risk

        allowed_tools = [
            tool for url, tool in merged
            if await self.is_tool_allowed(url, tool["function"]["name"], roles, store)
        ]
        return allowed_tools, merged_risk

    async def _ensure_listed(self, url: str) -> bool:
        """List `url` into the cache if it is not there yet; False if it is unreachable."""
        if url in self._tools_cache:
            return True
        try:
            tools, policy_map = await self._fetch_tools_from_url(url)
        except Exception as e:
            log.warning("MCP server %s unreachable, skipping its tools: %r", url, root_cause(e))
            return False
        self._tools_cache[url] = tools
        self._policy_cache[url] = policy_map
        return True


    async def is_tool_allowed(self, server: str, tool_name: str, roles: list[str], store) -> bool:
        """
        True if any of `roles` may call `tool_name` on `server`. Admins always
        pass. Anyone else needs the administrator's policy for that server's
        tool (store.get_tool_role_policy) to list one of their roles, or "*"
        for any signed-in user. No entry means default-deny: a tool server
        cannot open its own tool (S4), nor inherit the policy of a same-named
        tool on another server.
        See docs/security-requirements.md §3.6/§3.7.
        """
        if is_admin_role(roles):
            return True

        if self.declared_policy(server, tool_name) is None:
            return False

        record = await store.get_tool_role_policy(server, tool_name)
        if record is None:
            return False
        return ANY_ROLE in record.allowed_roles or bool(set(record.allowed_roles) & set(roles))


    async def resolve_tool_policy(self, server: str, tool_name: str, store) -> dict | None:
        """The declared policy of `tool_name` on `server`, listing the servers
        the agents use if it is not cached yet. A server no agent uses is never
        contacted: None."""
        declared = self.declared_policy(server, tool_name)
        if declared is None:
            await self.refresh_known_servers(store)
            return self.declared_policy(server, tool_name)
        return declared

    def known_tools(self) -> list[tuple[str, str, dict]]:
        """Every tool currently listed: (name, server URL, declared policy),
        sorted by name, then server. A name offered by two servers is listed
        twice. Only what the cache holds; refresh_known_servers first for the
        full picture."""
        return sorted(
            (tool["function"]["name"], url,
             dict(self._policy_cache.get(url, {}).get(tool["function"]["name"], {})))
            for url, tools in self._tools_cache.items()
            for tool in tools
        )

    def declared_policy(self, server: str, tool_name: str) -> dict | None:
        """What `server` declares for its tool `tool_name`, or None when that
        server (as cached) does not offer it."""
        return self._policy_cache.get(server, {}).get(tool_name)


    async def tool_server(self, name: str, mcp_urls: list[str] | None) -> str:
        """The MCP server that serves tool `name` for a session whose servers
        are `mcp_urls` (its agent's, else the default): the first of them that
        offers it, listing them once if none is cached yet (e.g. after a
        restart). Only these servers are considered, so a session can never
        reach a same-named tool on another agent's server."""
        urls = self._server_urls(mcp_urls)
        for _ in range(2):
            for url in urls:
                if self.declared_policy(url, name) is not None:
                    return url
            if all(url in self._tools_cache for url in urls):
                break
            await self.list_tools(urls)
        raise LookupError(f"no MCP server of this session provides tool '{name}'")

    async def call_tool(
        self,
        name: str,
        args: dict,
        mcp_urls: list[str] | None = None,
        user_id: str | None = None,
        roles: list[str] | None = None,
        server: str | None = None,
    ) -> str:
        """Execute a tool on the MCP server that serves it and return its string result.

        mcp_urls: the session's MCP servers (its agent's, else the default) —
        the tool must come from one of them. The server is resolved per tool
        (see tool_server), never by joining the list into a URL. `server`, when
        the caller already resolved it (an approved call runs where it was
        approved), must be one of them.

        user_id/roles: the ORIGINAL requesting user (not an approver, if this
        call is resuming after an escalation) — forwarded as a signed identity
        assertion (§3.9) so the MCP server can apply its own object-level
        scoping. Every real call site should pass these; omitting them sends no
        identity header at all rather than an unsigned one.
        """
        if server is None:
            mcp_url = await self.tool_server(name, mcp_urls)
        elif server in self._server_urls(mcp_urls):
            mcp_url = server
        else:
            raise PermissionError(f"tool '{name}' is not served by this session's MCP servers")

        headers = None
        if user_id is not None:
            headers = {identity.IDENTITY_HEADER: identity.mint_identity_assertion(user_id, roles or [], mcp_url)}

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
                self._tools_cache.pop(url, None)
                self._policy_cache.pop(url, None)


# The process-wide client. Its caches (tools and declared policies per server)
# must be shared by every caller — the engine lists tools, the tool handler
# resolves their server and policy, the reload route invalidates — so callers import this
# instance rather than constructing their own.
mcp_client = MCPClient(get_settings())
