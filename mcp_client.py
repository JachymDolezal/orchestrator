from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from config import Settings

settings = Settings()

# Risk levels for known tools.
# The MCP protocol has no standard risk field — in production this would come
# from tool annotations or a separate metadata endpoint.
_RISK_MAP: dict[str, str] = {
    "get_weather": "low",
    "send_alert": "medium",
}

_tools_cache: list[dict] | None = None


async def list_tools() -> tuple[list[dict], dict[str, str]]:
    """
    Returns:
        tools    — litellm-compatible tool schemas
        risk_map — {tool_name: risk_level}
    """
    global _tools_cache

    if _tools_cache is not None:
        return _tools_cache, _RISK_MAP

    async with streamablehttp_client(f"{settings.MCP_SERVER_URL}/mcp") as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.list_tools()

    tools = [
        {
            "type": "function",
            "function": {
                "name": t.name,
                "description": t.description,
                "parameters": t.inputSchema,
            },
        }
        for t in result.tools
    ]

    _tools_cache = tools
    return tools, _RISK_MAP


async def call_tool(name: str, args: dict) -> str:
    """Execute a tool and return its result as a string."""
    async with streamablehttp_client(f"{settings.MCP_SERVER_URL}/mcp") as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool(name, arguments=args)

    if not result.content:
        return ""
    return "\n".join(c.text for c in result.content if hasattr(c, "text"))


def invalidate_cache() -> None:
    global _tools_cache
    _tools_cache = None
