#!/usr/bin/env python3
"""
chat.py — interactive CLI for chatting with the orchestrator.

Usage:
    uv run python scripts/chat.py
    uv run python scripts/chat.py --base http://localhost:8000 --token dev-secret --session s1

Commands (type at the prompt):
    /cancel   — ask the agent to stop cleanly after the current tool call
    /quit     — exit

Keyboard shortcuts:
    Ctrl+C during a run  — same as /cancel; second Ctrl+C force-quits
    Ctrl+D               — quit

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

RESET   = "\033[0m"
BOLD    = "\033[1m"
DIM     = "\033[2m"
CYAN    = "\033[36m"
YELLOW  = "\033[33m"
RED     = "\033[31m"
GREEN   = "\033[32m"
MAGENTA = "\033[35m"
BLUE    = "\033[34m"

def c(text: str, *codes: str) -> str:
    if not sys.stdout.isatty():
        return text
    return "".join(codes) + text + RESET


# ── Meta-tool names — suppressed from raw tool_call display ──────────────────
# These are engine-internal; the dedicated plan/step events give a cleaner view.

_META_TOOL_NAMES = {"create_plan", "start_step", "ask_user"}


# ── SSE parser ────────────────────────────────────────────────────────────────

def iter_sse_events(lines):
    """Yield (event_name, data_str) pairs from a raw SSE line iterator."""
    event_name = "message"
    data_parts = []

    for line in lines:
        if line.startswith(":"):
            continue  # heartbeat / comment

        if line == "":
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


# ── HTTP helpers ──────────────────────────────────────────────────────────────

def ensure_session(client: httpx.Client, base: str, session: str) -> None:
    """Messages go only to an existing session; create it on first use."""
    if client.get(f"{base}/sessions/{session}").status_code == 404:
        client.post(f"{base}/sessions", json={"session_id": session}).raise_for_status()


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


def post_cancel(client: httpx.Client, base: str, session: str) -> bool:
    """Request a light cancellation. Returns True if the server accepted it."""
    try:
        resp = client.post(f"{base}/chat/{session}/cancel")
    except httpx.ConnectError:
        return False
    if resp.status_code == 400:
        print(c("[not running] No active run to cancel.", YELLOW))
        return False
    resp.raise_for_status()
    print(c("[cancel] Requested — stopping after current tool…", YELLOW))
    return True


# ── Stream reader ─────────────────────────────────────────────────────────────

def read_stream(client: httpx.Client, base: str, session: str) -> str:
    """
    Open the SSE stream and print events until a terminal event arrives.

    Returns the stop reason:
        "completed"      — normal finish or plan failure (session.completed received)
        "awaiting_input" — agent paused with a question (session.awaiting_input received)
        "error"          — unhandled error event
    """
    in_assistant_turn = False
    stop_reason = "completed"

    with client.stream("GET", f"{base}/chat/{session}/stream", timeout=120) as r:
        r.raise_for_status()

        for event_name, data_str in iter_sse_events(r.iter_lines()):
            try:
                data = json.loads(data_str) if data_str else {}
            except json.JSONDecodeError:
                continue

            def _end_turn():
                nonlocal in_assistant_turn
                if in_assistant_turn:
                    print()
                    in_assistant_turn = False

            # ── text output ──────────────────────────────────────────────────
            if event_name == "text_delta":
                if not in_assistant_turn:
                    print(c("\nAssistant: ", BOLD + CYAN), end="", flush=True)
                    in_assistant_turn = True
                print(data.get("text", ""), end="", flush=True)

            # ── tool calls (real MCP tools only) ─────────────────────────────
            elif event_name == "tool_call.started":
                tool = data.get("tool", "?")
                if tool in _META_TOOL_NAMES:
                    continue  # plan/step events provide a cleaner display
                _end_turn()
                args_str = json.dumps(data.get("args", {}), ensure_ascii=False)
                if len(args_str) > 200:
                    args_str = args_str[:197] + "…"
                print(c(f"\n[tool] {tool}({args_str})", DIM + YELLOW))

            elif event_name == "tool_call.result":
                if data.get("tool", "") in _META_TOOL_NAMES:
                    continue
                result = data.get("result", "")
                print(c(f"[result] {result[:200]}", DIM))

            # ── approval flow ─────────────────────────────────────────────────
            elif event_name == "approval_request.created":
                _end_turn()
                tool = data.get("tool", "?")
                risk = data.get("risk", "?")
                print(c(f"\n[approval required] tool={tool}  risk={risk}", BOLD + YELLOW))
                if risk == "high":
                    print(c(
                        "[waiting] Approval delegated to external approver"
                        " (see webhook_approver terminal)…",
                        DIM + YELLOW,
                    ))
                else:
                    try:
                        answer = input(c("Approve? [y/N]: ", BOLD)).strip().lower()
                    except (EOFError, KeyboardInterrupt):
                        answer = "n"
                    post_confirm(client, base, session, answer == "y")

            elif event_name == "approval_request.resolved":
                _end_turn()
                decision = data.get("decision", "?")
                decided_by = data.get("decided_by", "?")
                color = GREEN if decision == "approved" else RED
                print(c(f"[approval {decision}] by {decided_by}", BOLD + color))

            # ── plan events ───────────────────────────────────────────────────
            elif event_name == "plan.created":
                _end_turn()
                goal = data.get("goal", "")
                steps = data.get("steps", [])
                print(c(f"\n[plan] {goal}", BOLD + MAGENTA))
                for i, step in enumerate(steps, 1):
                    desc = step.get("description") or step.get("id", "?")
                    print(c(f"  {i}. {desc}", MAGENTA))

            elif event_name == "plan.step.started":
                _end_turn()
                desc = data.get("description") or data.get("step_id", "?")
                print(c(f"[plan] → {desc}", MAGENTA))

            elif event_name == "plan.step.completed":
                _end_turn()
                print(c(f"[plan] ✓ {data.get('step_id', '?')}", DIM + GREEN))

            elif event_name == "plan.step.failed":
                _end_turn()
                step_id = data.get("step_id", "?")
                reason  = data.get("reason", "")
                print(c(f"[plan] ✗ {step_id}: {reason}", RED))

            elif event_name == "plan.failed":
                _end_turn()
                print(c("\n[plan failed] Max failures reached. Summary follows.", BOLD + RED))

            elif event_name == "plan.cancelled":
                _end_turn()
                print(c("[plan] Cancelled.", YELLOW))

            # ── session terminal events ───────────────────────────────────────
            elif event_name == "session.awaiting_input":
                _end_turn()
                question = data.get("question", "")
                print(c(f"\n[question] {question}", BOLD + BLUE))
                stop_reason = "awaiting_input"
                break

            elif event_name == "session.cancelled":
                _end_turn()
                # session.completed follows; keep reading until it arrives

            elif event_name == "session.completed":
                _end_turn()
                print()
                break

            elif event_name == "error":
                _end_turn()
                print(c(f"\n[error] {data.get('message', 'unknown error')}", RED))
                stop_reason = "error"
                break

    return stop_reason


# ── History loader ────────────────────────────────────────────────────────────

def load_history(client: httpx.Client, base: str, session: str) -> None:
    """Fetch and print previous messages for this session."""
    try:
        resp = client.get(f"{base}/sessions/{session}")
        if resp.status_code == 404:
            return
        resp.raise_for_status()
        data = resp.json()
        messages = data.get("messages", [])
        if not messages:
            return
        print(c(f"── history ({len(messages)} messages) ───────────────────────", DIM))
        for msg in messages:
            role    = msg.get("role", "?")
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


# ── Main REPL ─────────────────────────────────────────────────────────────────

def main() -> None:
    args = parse_args()
    headers = {"Authorization": f"Bearer {args.token}"}

    print(c(f"Orchestrator chat  •  {args.base}  •  session={args.session}", DIM))
    print(c("Type your message and press Enter. /cancel to stop a run. Ctrl+C or Ctrl+D to quit.\n", DIM))

    with httpx.Client(headers=headers, timeout=30) as client:
        ensure_session(client, args.base, args.session)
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
            if user_input.lower() == "/cancel":
                post_cancel(client, args.base, args.session)
                continue

            if not post_message(client, args.base, args.session, user_input):
                continue

            try:
                read_stream(client, args.base, args.session)
                # "awaiting_input" — agent asked a question; REPL continues for the answer
                # "completed" / "error" — nothing extra needed
            except KeyboardInterrupt:
                # Ctrl+C mid-run → cancel cleanly, then drain the remaining stream
                print()
                if post_cancel(client, args.base, args.session):
                    try:
                        read_stream(client, args.base, args.session)
                    except (KeyboardInterrupt, Exception):
                        pass
            except httpx.HTTPStatusError as e:
                print(c(f"[http error] {e.response.status_code}: {e.response.text}", RED))
            except httpx.ConnectError:
                print(c(f"[connection error] Could not reach {args.base}", RED))


if __name__ == "__main__":
    main()
