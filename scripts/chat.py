#!/usr/bin/env python3
"""
chat.py — interactive CLI for chatting with the orchestrator.

Usage:
    python scripts/chat.py
    python scripts/chat.py --base http://localhost:8000 --token dev-secret --session s1

Environment variables (override defaults):
    ORCHESTRATOR_BASE    base URL       (default: http://localhost:8000)
    ORCHESTRATOR_TOKEN   bearer token   (default: dev-secret)
    ORCHESTRATOR_SESSION session id     (default: default)
"""

import argparse
import json
import os
import sys

import httpx


# ── Config ───────────────────────────────────────────────────────────────────

def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Chat with the orchestrator.")
    p.add_argument("--base",    default=os.getenv("ORCHESTRATOR_BASE",    "http://localhost:8000"))
    p.add_argument("--token",   default=os.getenv("ORCHESTRATOR_TOKEN",   "dev-secret"))
    p.add_argument("--session", default=os.getenv("ORCHESTRATOR_SESSION", "default"))
    return p.parse_args()


# ── ANSI helpers ─────────────────────────────────────────────────────────────

RESET  = "\033[0m"
BOLD   = "\033[1m"
DIM    = "\033[2m"
CYAN   = "\033[36m"
YELLOW = "\033[33m"
RED    = "\033[31m"
GREEN  = "\033[32m"

def c(text: str, *codes: str) -> str:
    if not sys.stdout.isatty():
        return text
    return "".join(codes) + text + RESET


# ── SSE parser ───────────────────────────────────────────────────────────────
# SSE events are separated by blank lines.  Each event may have multiple
# field lines:  "id: …", "event: …", "data: …"
# We accumulate fields until a blank line, then yield the parsed event.

def iter_sse_events(lines):
    """Yield (event_name, data_str) pairs from raw SSE line iterator."""
    event_name = "message"
    data_parts = []

    for line in lines:
        # httpx iter_lines strips the trailing \r\n but keeps leading content
        if line.startswith(":"):
            continue  # heartbeat / comment

        if line == "":
            # blank line → dispatch current event
            if data_parts:
                yield event_name, "\n".join(data_parts)
            event_name = "message"
            data_parts = []
            continue

        if ":" in line:
            field, _, value = line.partition(":")
            value = value.lstrip(" ")
            if field == "event":
                event_name = value
            elif field == "data":
                data_parts.append(value)
            # id / retry fields are ignored for now
        # lines without ':' are field names with empty value — ignore


# ── HTTP helpers ─────────────────────────────────────────────────────────────

def post_message(client: httpx.Client, base: str, session: str, message: str) -> bool:
    try:
        resp = client.post(f"{base}/chat/{session}/message", json={"message": message})
    except httpx.ConnectError:
        print(c(f"\n[connection error] Could not reach {base}", RED))
        return False

    if resp.status_code == 409:
        print(c("\n[busy] Agent is already running — please wait.", YELLOW))
        return False
    if resp.status_code == 401:
        print(c("\n[auth error] Invalid token.", RED))
        return False
    resp.raise_for_status()
    return True


def post_confirm(client: httpx.Client, base: str, session: str, approved: bool) -> None:
    resp = client.post(f"{base}/chat/{session}/confirm", json={"approved": approved})
    resp.raise_for_status()


# ── Stream reader ────────────────────────────────────────────────────────────

def read_stream(client: httpx.Client, base: str, session: str) -> None:
    """Open the SSE stream and print events until session.completed or error."""
    in_assistant_turn = False

    with client.stream("GET", f"{base}/chat/{session}/stream", timeout=120) as r:
        r.raise_for_status()

        for event_name, data_str in iter_sse_events(r.iter_lines()):
            try:
                data = json.loads(data_str) if data_str else {}
            except json.JSONDecodeError:
                continue

            if event_name == "text_delta":
                text = data.get("text", "")
                if not in_assistant_turn:
                    print(c("\nAssistant: ", BOLD + CYAN), end="", flush=True)
                    in_assistant_turn = True
                print(text, end="", flush=True)

            elif event_name == "tool_call.started":
                if in_assistant_turn:
                    print()
                    in_assistant_turn = False
                tool = data.get("tool", "?")
                args = json.dumps(data.get("args", {}), ensure_ascii=False)
                print(c(f"\n[tool] {tool}({args})", DIM + YELLOW))

            elif event_name == "tool_call.result":
                result = data.get("result", "")
                print(c(f"[result] {result[:200]}", DIM))

            elif event_name == "approval_request.created":
                if in_assistant_turn:
                    print()
                    in_assistant_turn = False
                tool = data.get("tool", "?")
                risk = data.get("risk", "?")
                print(c(f"\n[approval required] tool={tool}  risk={risk}", BOLD + YELLOW))
                if risk == "high":
                    print(c("[waiting] Approval delegated to external approver (see webhook_approver terminal)…", DIM + YELLOW))
                else:
                    try:
                        answer = input(c("Approve? [y/N]: ", BOLD)).strip().lower()
                    except (EOFError, KeyboardInterrupt):
                        answer = "n"
                    approved = answer == "y"
                    post_confirm(client, base, session, approved)

            elif event_name == "approval_request.resolved":
                if in_assistant_turn:
                    print()
                    in_assistant_turn = False
                decision = data.get("decision", "?")
                decided_by = data.get("decided_by", "?")
                color = GREEN if decision == "approved" else RED
                print(c(f"[approval {decision}] by {decided_by}", BOLD + color))

            elif event_name == "session.completed":
                if in_assistant_turn:
                    print()
                    in_assistant_turn = False
                print()
                break

            elif event_name == "error":
                if in_assistant_turn:
                    print()
                    in_assistant_turn = False
                msg = data.get("message", "unknown error")
                print(c(f"\n[error] {msg}", RED))
                break


# ── History loader ────────────────────────────────────────────────────────────

def load_history(client: httpx.Client, base: str, session: str) -> None:
    """Fetch and print previous messages for this session."""
    try:
        resp = client.get(f"{base}/sessions/{session}")
        if resp.status_code == 404:
            return  # new session, nothing to show
        resp.raise_for_status()
        data = resp.json()
        messages = data.get("messages", [])
        if not messages:
            return
        print(c(f"── history ({len(messages)} messages) ───────────────────────", DIM))
        for msg in messages:
            role = msg.get("role", "?")
            content = msg.get("content") or ""
            if not content:
                continue
            if role == "user":
                print(c("You: ", BOLD + GREEN) + content)
            elif role == "assistant":
                print(c("Assistant: ", BOLD + CYAN) + content)
        print(c("── continuing ───────────────────────────────────────────\n", DIM))
    except Exception:
        pass  # history is best-effort


# ── Main REPL ────────────────────────────────────────────────────────────────

def main() -> None:
    args = parse_args()
    headers = {"Authorization": f"Bearer {args.token}"}

    print(c(f"Orchestrator chat  •  {args.base}  •  session={args.session}", DIM))
    print(c("Type your message and press Enter.  Ctrl+C or Ctrl+D to quit.\n", DIM))

    with httpx.Client(headers=headers, timeout=30) as client:
        load_history(client, args.base, args.session)
        while True:
            try:
                user_input = input(c("You: ", BOLD + GREEN)).strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break

            if not user_input:
                continue
            if user_input.lower() in ("/quit", "/exit", "exit", "quit"):
                break

            if not post_message(client, args.base, args.session, user_input):
                continue

            try:
                read_stream(client, args.base, args.session)
            except httpx.HTTPStatusError as e:
                print(c(f"[http error] {e.response.status_code}: {e.response.text}", RED))
            except httpx.ConnectError:
                print(c(f"[connection error] Could not reach {args.base}", RED))


if __name__ == "__main__":
    main()
