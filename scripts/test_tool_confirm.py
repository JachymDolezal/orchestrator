"""
test_tool_confirm.py — sends a message that triggers send_alert (medium risk),
reads SSE until approval_request.created, then approves and reads to completion.

Expected event sequence:
  tool_call.started → approval_request.created
  [confirm approve]
  tool_call.result → text_delta → session.completed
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


def read_stream_until_approval() -> str | None:
    """Read SSE until approval_request.created. Returns the request_id."""
    print("\n── SSE stream (waiting for approval) ───────")
    request_id = None
    with httpx.stream("GET", f"{BASE}/chat/{SESSION}/stream", headers=HEADERS, timeout=60) as r:
        for line in r.iter_lines():
            if not line or line.startswith(":"):
                continue
            print(line)
            if line.startswith("data:"):
                payload = json.loads(line[len("data:"):].strip())
                if payload.get("event") == "approval_request.created":
                    request_id = payload["data"].get("request_id")
                    break
    print("── paused, waiting for confirmation ────────\n")
    return request_id


def confirm(approved: bool):
    resp = httpx.post(
        f"{BASE}/chat/{SESSION}/confirm",
        json={"approved": approved},
        headers=HEADERS,
    )
    print(f"POST /confirm (approved={approved}) → {resp.status_code} {resp.json()}")
    resp.raise_for_status()


def read_stream_to_completion():
    print("\n── SSE stream (post-confirm) ────────────────")
    with httpx.stream("GET", f"{BASE}/chat/{SESSION}/stream", headers=HEADERS, timeout=60) as r:
        for line in r.iter_lines():
            if not line or line.startswith(":"):
                continue
            print(line)
            if '"session.completed"' in line or '"error"' in line:
                break
    print("── end ─────────────────────────────────────\n")


if __name__ == "__main__":
    msg = " ".join(sys.argv[1:]) or "Send an alert: disk usage above 90%."
    ensure_session()
    post_message(msg)
    read_stream_until_approval()

    answer = input("Approve tool call? [y/N]: ").strip().lower()
    confirm(approved=(answer == "y"))

    read_stream_to_completion()
