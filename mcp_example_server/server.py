from mcp.server.fastmcp import FastMCP

mcp = FastMCP("example-server")


@mcp.tool()
async def get_weather(city: str) -> str:
    """Returns the current weather for a given city."""
    fake_data = {
        "london": "Cloudy, 12°C",
        "prague": "Sunny, 18°C",
        "new york": "Rainy, 9°C",
    }
    return fake_data.get(city.lower(), f"Sunny, 22°C (default for {city})")


@mcp.tool()
async def send_alert(message: str) -> str:
    """Sends an alert message to the operations team."""
    print(f"[ALERT SENT] {message}")
    return f"Alert sent successfully: '{message}'"


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(mcp.streamable_http_app(), host="0.0.0.0", port=8001)
