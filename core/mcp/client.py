"""MCP client — uses the MCP SDK's Streamable HTTP transport."""

import json

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from config import Settings

settings = Settings()

_POLICY_MARKER = "::policy::"

# Cached tool manifest and policy map, populated on first list_tools() call.
# policy map: tool_name → raw policy dict from the tool's ::policy:: annotation
_tools_cache: list[dict] | None = None
_policy_map_cache: dict[str, dict] | None = None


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
    policy_raw = parts[1].strip().splitlines()[0].strip()  # first line after marker

    try:
        policy = json.loads(policy_raw)
    except json.JSONDecodeError:
        policy = {"risk": "medium"}

    return description, policy


async def list_tools() -> tuple[list[dict], dict[str, str]]:
    """
    Fetch the tool manifest from the MCP server.
    Returns (litellm-compatible tool schemas, risk_map).
    Policy metadata is cached separately and accessible via get_tool_policy().
    Results are cached for the lifetime of the process.
    """
    global _tools_cache, _policy_map_cache

    if _tools_cache is not None and _policy_map_cache is not None:
        return _tools_cache, {name: p["risk"] for name, p in _policy_map_cache.items()}

    async with streamablehttp_client(f"{settings.MCP_SERVER_URL}/mcp") as (read, write, _):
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

    _tools_cache = litellm_tools
    _policy_map_cache = policy_map

    risk_map = {name: p["risk"] for name, p in policy_map.items()}
    return _tools_cache, risk_map


def get_tool_policy(tool_name: str) -> dict:
    """
    Return the full policy dict for a tool, e.g.:
        {"risk": "high", "approver_role": "manager", "approval_policy": "ops-alerts"}

    Falls back to {"risk": "medium"} if the cache is cold or the tool is unknown.
    The cache is always warm by the time a tool call is being handled (list_tools
    is called at the top of every loop iteration).
    """
    if _policy_map_cache is None:
        return {"risk": "medium"}
    return _policy_map_cache.get(tool_name, {"risk": "medium"})


async def call_tool(name: str, args: dict) -> str:
    """Execute a tool on the MCP server and return its string result."""
    async with streamablehttp_client(f"{settings.MCP_SERVER_URL}/mcp") as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool(name, args)

    text_parts = [c.text for c in result.content if hasattr(c, "text")]
    return " ".join(text_parts) if text_parts else str(result.content)


def invalidate_cache() -> None:
    global _tools_cache, _policy_map_cache
    _tools_cache = None
    _policy_map_cache = None
