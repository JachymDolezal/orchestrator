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


def ensure_session():
    """Messages go only to an existing session; create it on first use."""
    if httpx.get(f"{BASE}/sessions/{SESSION}", headers=HEADERS).status_code == 404:
        httpx.post(f"{BASE}/sessions", json={"session_id": SESSION}, headers=HEADERS).raise_for_status()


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
    in_text = False
    event_type = None
    with httpx.stream("GET", f"{BASE}/chat/{SESSION}/stream", headers=HEADERS, timeout=60) as r:
        for line in r.iter_lines():
            if line.startswith("event:"):
                event_type = line[len("event:"):].strip()
            elif line.startswith("data:"):
                data = json.loads(line[len("data:"):].strip())
                if event_type == "text_delta":
                    if not in_text:
                        print("text: ", end="", flush=True)
                        in_text = True
                    print(data.get("text", ""), end="", flush=True)
                else:
                    if in_text:
                        print()
                        in_text = False
                    print(f"[{event_type}] {json.dumps(data)}")
                    if event_type in ("session.completed", "error"):
                        break
                event_type = None
    print("── end ─────────────────────────────────────\n")


if __name__ == "__main__":
    msg = " ".join(sys.argv[1:]) or "What's the weather like in Prague?"
    ensure_session()
    post_message(msg)
    read_stream()
