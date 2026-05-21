"""MCP client — multi-server support with per-URL caching."""

import json

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from config import Settings

settings = Settings()

_POLICY_MARKER = "::policy::"

# Per-URL caches. Keys are MCP server base URLs.
_tools_cache: dict[str, list[dict]] = {}        # mcp_url → litellm tool list
_policy_cache: dict[str, dict[str, dict]] = {}  # mcp_url → {tool_name: policy}
# Routing map: which server handles which tool (populated by list_tools)
_tool_origin: dict[str, str] = {}               # tool_name → mcp_url


def _parse_tool_description(raw: str) -> tuple[str, dict]:
    """
    Split a tool description into (llm_visible_description, policy_dict).

    Tools embed their approval policy inline:

        Does the useful thing.

        ::policy::{"risk":"high","approver_role":"manager","approval_policy":"ops-alerts"}

    The ::policy:: line is stripped so the LLM only sees the human description.
    If no marker is present the policy dict defaults to {"risk": "medium"}.
    """
    if _POLICY_MARKER not in raw:
        return raw.strip(), {"risk": "medium"}

    parts = raw.split(_POLICY_MARKER, 1)
    description = parts[0].strip()
    policy_raw = parts[1].strip().splitlines()[0].strip()

    try:
        policy = json.loads(policy_raw)
    except json.JSONDecodeError:
        policy = {"risk": "medium"}

    return description, policy


async def _fetch_tools_from_url(mcp_url: str) -> tuple[list[dict], dict[str, dict]]:
    """Fetch and parse tools from a single MCP server URL. Returns (tools, policy_map)."""
    async with streamablehttp_client(f"{mcp_url}/mcp") as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.list_tools()

    policy_map: dict[str, dict] = {}
    litellm_tools: list[dict] = []

    for t in result.tools:
        description, policy = _parse_tool_description(t.description or "")
        policy_map[t.name] = policy
        litellm_tools.append({
            "type": "function",
            "function": {
                "name": t.name,
                "description": description,
                "parameters": t.inputSchema,
            },
        })

    return litellm_tools, policy_map


async def list_tools(mcp_urls: list[str] | None = None) -> tuple[list[dict], dict[str, str]]:
    """
    Fetch the tool manifest from one or more MCP servers.

    mcp_urls: list of server base URLs. Falls back to settings.MCP_SERVER_URL when empty/None.
    Results are cached per URL. Returns merged (litellm-compatible tools, risk_map).
    """
    urls = mcp_urls or [settings.MCP_SERVER_URL]

    merged_tools: list[dict] = []
    merged_risk: dict[str, str] = {}

    for url in urls:
        if url not in _tools_cache:
            tools, policy_map = await _fetch_tools_from_url(url)
            _tools_cache[url] = tools
            _policy_cache[url] = policy_map

        for tool in _tools_cache[url]:
            tool_name = tool["function"]["name"]
            _tool_origin[tool_name] = url

        merged_tools.extend(_tools_cache[url])
        for name, policy in _policy_cache[url].items():
            merged_risk[name] = policy["risk"]

    return merged_tools, merged_risk


def get_tool_policy(tool_name: str) -> dict:
    """
    Return the full policy dict for a tool.
    Falls back to {"risk": "medium"} if tool is unknown or cache is cold.
    """
    origin = _tool_origin.get(tool_name)
    if origin is None:
        return {"risk": "medium"}
    return _policy_cache.get(origin, {}).get(tool_name, {"risk": "medium"})


async def call_tool(name: str, args: dict, mcp_urls: list[str] | None = None) -> str:
    """Execute a tool on the correct MCP server and return its string result."""
    origin = _tool_origin.get(name)
    if origin is None:
        # Fallback: try the first URL in the list (or global default)
        urls = mcp_urls or [settings.MCP_SERVER_URL]
        origin = urls[0]

    async with streamablehttp_client(f"{origin}/mcp") as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool(name, args)

    text_parts = [c.text for c in result.content if hasattr(c, "text")]
    return " ".join(text_parts) if text_parts else str(result.content)


def invalidate_cache(mcp_urls: list[str] | None = None) -> None:
    """
    Clear tool caches.
    mcp_urls=None clears everything; otherwise clears only the specified URLs.
    """
    if mcp_urls is None:
        _tools_cache.clear()
        _policy_cache.clear()
        _tool_origin.clear()
    else:
        for url in mcp_urls:
            if url in _tools_cache:
                # Remove routing entries that pointed to this URL
                stale = [name for name, origin in _tool_origin.items() if origin == url]
                for name in stale:
                    _tool_origin.pop(name, None)
                _tools_cache.pop(url, None)
                _policy_cache.pop(url, None)
