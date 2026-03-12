import httpx
import asyncio

async def test_publish():
    url = "http://localhost:8000/publish"

    # Test payload 1: Matches TextDeltaEvent
    text_delta_payload = {
        "event": "TextDeltaEvent",  # Used by the discriminator
        "data": {
            "chunk": "Hello from httpx!",
            "part_num": 1,
            "end": False
        }
    }

    # Test payload 2: Matches ToolCallStartedEvent
    tool_call_payload = {
        "event": "ToolCallStartedEvent",
        "data": {
            "tool_name": "database_query",
            "tool_data": 123
        }
    }

    async with httpx.AsyncClient() as client:
        print("Sending TextDeltaEvent...")
        response1 = await client.post(url, json=text_delta_payload)
        print(f"Status: {response1.status_code} | Response: {response1.json()}\n")

        await asyncio.sleep(1)  # Brief pause between events

        print("Sending ToolCallStartedEvent...")
        response2 = await client.post(url, json=tool_call_payload)
        print(f"Status: {response2.status_code} | Response: {response2.json()}")

if __name__ == "__main__":
    asyncio.run(test_publish())
