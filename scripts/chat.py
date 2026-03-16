#!/usr/bin/env python3
"""
chat.py — interactive CLI for chatting with the orchestrator.

Usage:
    python scripts/chat.py
    python scripts/chat.py --base http://localhost:8000 --token dev-secret --session s1

Environment variables (override defaults):
    ORCHESTRATOR_BASE   base URL        (default: http://localhost:8000)
    ORCHESTRATOR_TOKEN  bearer token    (default: dev-secret)
    ORCHESTRATOR_SESSION session id     (default: s1)
"""

import argparse
import json
import os
import sys

import httpx


# ── Config ──────────────────────────────────────────────────────────────────

def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Chat with the orchestrator.")
    p.add_argument("--base", default=os.getenv("ORCHESTRATOR_BASE", "http://localhost:8000"))
    p.add_argument("--token", default=os.getenv("ORCHESTRATOR_TOKEN", "dev-secret"))
    p.add_argument("--session", default=os.getenv("ORCHESTRATOR_SESSION", "s1"))
    return p.parse_args()


# ── Output helpers ───────────────────────────────────────────────────────────

RESET  = "\033[0m"
BOLD   = "\033[1m"
DIM    = "\033[2m"
CYAN   = "\033[36m"
YELLOW = "\033[33m"
RED    = "\033[31m"
GREEN  = "\033[32m"

def _colored(text: str, *codes: str) -> str:
    if not sys.stdout.isatty():
        return text
    return "".join(codes) + text + RESET


# ── HTTP helpers ─────────────────────────────────────────────────────────────

def post_message(client: httpx.Client, base: str, session: str, message: str) -> None:
    resp = client.post(f"{base}/chat/{session}/message", json={"message": message})
    if resp.status_code == 409:
        print(_colored("Agent is already running — please wait.", YELLOW))
        sys.exit(1)
    resp.raise_for_status()


def confirm_tool(client: httpx.Client, base: str, session: str, approved: bool) -> None:
    resp = client.post(f"{base}/chat/{session}/confirm", json={"approved": approved})
    resp.raise_for_status()


# ── SSE stream reader ────────────────────────────────────────────────────────

def read_stream(client: httpx.Client, base: str, session: str) -> None:
    """
    Read the SSE stream, printing output as it arrives.
    Blocks until session.completed or error, pausing for tool approvals.
    """
    in_assistant_turn = False

    with client.stream("GET", f"{base}/chat/{session}/stream", timeout=120) as r:
        for raw_line in r.iter_lines():
            if not raw_line or raw_line.startswith(":"):
                continue  # heartbeat or blank

            if not raw_line.startswith("data:"):
                continue

            try:
                payload = json.loads(raw_line[len("data:"):].strip())
            except json.JSONDecodeError:
                continue

            event = payload.get("event")
            data  = payload.get("data", {})

            if event == "text_delta":
                text = data.get("text", "")
                if not in_assistant_turn:
                    print(_colored("\nAssistant: ", BOLD + CYAN), end="", flush=True)
                    in_assistant_turn = True
                print(text, end="", flush=True)

            elif event == "tool_call.started":
                if in_assistant_turn:
                    print()  # newline after streaming text
                    in_assistant_turn = False
                tool = data.get("tool", "?")
                args = json.dumps(data.get("args", {}), ensure_ascii=False)
                print(_colored(f"\n[tool] {tool}({args})", DIM + YELLOW))

            elif event == "tool_call.result":
                result = data.get("result", "")
                print(_colored(f"[result] {result}", DIM))

            elif event == "approval_request.created":
                if in_assistant_turn:
                    print()
                    in_assistant_turn = False
                tool = data.get("tool", "?")
                risk = data.get("risk", "?")
                print(_colored(f"\n[approval required] tool={tool}  risk={risk}", BOLD + YELLOW))
                # Pause the stream and ask user
                answer = _prompt_approval()
                confirm_tool(client, base, session, approved=(answer == "y"))
                # Continue reading

            elif event == "session.completed":
                if in_assistant_turn:
                    print()
                    in_assistant_turn = False
                print()
                break

            elif event == "error":
                if in_assistant_turn:
                    print()
                    in_assistant_turn = False
                msg = data.get("message", "unknown error")
                print(_colored(f"\n[error] {msg}", RED))
                break


def _prompt_approval() -> str:
    try:
        answer = input(_colored("Approve? [y/N]: ", BOLD)).strip().lower()
    except (EOFError, KeyboardInterrupt):
        answer = "n"
    return answer if answer in ("y", "n") else "n"


# ── Main REPL ────────────────────────────────────────────────────────────────

def main() -> None:
    args = parse_args()
    headers = {"Authorization": f"Bearer {args.token}"}

    print(_colored(f"Orchestrator chat  •  {args.base}  •  session={args.session}", DIM))
    print(_colored("Type your message and press Enter. Ctrl+C or Ctrl+D to quit.\n", DIM))

    with httpx.Client(base_url=args.base, headers=headers, timeout=30) as client:
        while True:
            try:
                user_input = input(_colored("You: ", BOLD + GREEN)).strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break

            if not user_input:
                continue

            if user_input.lower() in ("/quit", "/exit", "exit", "quit"):
                break

            try:
                post_message(client, args.base, args.session, user_input)
                read_stream(client, args.base, args.session)
            except httpx.HTTPStatusError as e:
                print(_colored(f"[http error] {e.response.status_code}: {e.response.text}", RED))
            except httpx.ConnectError:
                print(_colored(f"[connection error] Could not reach {args.base}", RED))


if __name__ == "__main__":
    main()
