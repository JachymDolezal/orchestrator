"""MCP client — uses the MCP SDK's Streamable HTTP transport."""

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from config import Settings

settings = Settings()

# Cached tool manifest and risk map, populated on first list_tools() call
_tools_cache: list[dict] | None = None
_risk_map_cache: dict[str, str] | None = None

# Fallback risk levels for tools that don't declare risk in their manifest.
_STATIC_RISK_MAP: dict[str, str] = {
    "get_weather": "low",
    "send_alert": "medium",
}


async def list_tools() -> tuple[list[dict], dict[str, str]]:
    """
    Fetch the tool manifest from the MCP server.
    Returns (litellm-compatible tool schemas, risk map).
    Results are cached for the lifetime of the process.
    """
    global _tools_cache, _risk_map_cache

    if _tools_cache is not None and _risk_map_cache is not None:
        return _tools_cache, _risk_map_cache

    async with streamablehttp_client(f"{settings.MCP_SERVER_URL}/mcp") as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.list_tools()

    litellm_tools = [
        {
            "type": "function",
            "function": {
                "name": t.name,
                "description": t.description or "",
                "parameters": t.inputSchema,
            },
        }
        for t in result.tools
    ]

    risk_map = {
        t.name: _STATIC_RISK_MAP.get(t.name, "medium")
        for t in result.tools
    }

    _tools_cache = litellm_tools
    _risk_map_cache = risk_map
    return _tools_cache, _risk_map_cache


async def call_tool(name: str, args: dict) -> str:
    """Execute a tool on the MCP server and return its string result."""
    async with streamablehttp_client(f"{settings.MCP_SERVER_URL}/mcp") as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool(name, args)

    text_parts = [c.text for c in result.content if hasattr(c, "text")]
    return " ".join(text_parts) if text_parts else str(result.content)


def invalidate_cache() -> None:
    global _tools_cache, _risk_map_cache
    _tools_cache = None
    _risk_map_cache = None
