"""
test_basic_chat.py — sends a message that triggers get_weather (low risk, auto-executes)
and reads the SSE stream to completion.

Expected event sequence:
  tool_call.started → tool_call.result → text_delta → session.completed
"""

import httpx
import json
import sys

BASE = "http://localhost:8000"
TOKEN = "dev-secret"
SESSION = "s1"
HEADERS = {"Authorization": f"Bearer {TOKEN}"}


def post_message(message: str):
    resp = httpx.post(
        f"{BASE}/chat/{SESSION}/message",
        json={"message": message},
        headers=HEADERS,
    )
    print(f"POST /message → {resp.status_code} {resp.json()}")
    resp.raise_for_status()


def read_stream():
    print("\n── SSE stream ──────────────────────────────")
    with httpx.stream("GET", f"{BASE}/chat/{SESSION}/stream", headers=HEADERS, timeout=60) as r:
        for line in r.iter_lines():
            if not line or line.startswith(":"):
                continue
            print(line)
            if '"session.completed"' in line or '"error"' in line:
                break
    print("── end ─────────────────────────────────────\n")


if __name__ == "__main__":
    msg = " ".join(sys.argv[1:]) or "What's the weather like in Prague?"
    post_message(msg)
    read_stream()
