#!/usr/bin/env python3
"""
webhook_approver.py — local demo webhook receiver for escalation approvals.

Starts a lightweight HTTP server, registers its URL with the orchestrator's
.env, then waits for incoming approval requests and lets you approve or reject
them interactively.

Usage:
    uv run python scripts/webhook_approver.py
    uv run python scripts/webhook_approver.py --port 9000 --update-env

Steps:
    1. Run this script (it will tell you what WEBHOOK_URL to set).
    2. If you pass --update-env it patches .env and prints a reminder to
       restart the orchestrator.
    3. In another terminal chat normally — when a high-risk tool is triggered
       the approval request will appear here.
    4. Press y/n to approve or reject.
"""

import argparse
import hashlib
import hmac
import json
import os
import pathlib
import queue
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import httpx

# ── Config ────────────────────────────────────────────────────────────────────

ROOT = pathlib.Path(__file__).parent.parent
ENV_FILE = ROOT / ".env"


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Local webhook receiver for approval escalations.")
    p.add_argument("--base",       default=os.getenv("ORCHESTRATOR_BASE",  "http://localhost:8000"))
    p.add_argument("--token",      default=os.getenv("ORCHESTRATOR_TOKEN", "dev-secret"))
    p.add_argument("--port",       default=int(os.getenv("WEBHOOK_PORT", "9000")), type=int)
    p.add_argument("--secret",     default=os.getenv("WEBHOOK_SECRET", ""),
                   help="HMAC secret — must match WEBHOOK_SECRET in .env")
    p.add_argument("--update-env", action="store_true",
                   help="Patch .env with WEBHOOK_URL and WEBHOOK_SECRET then exit")
    return p.parse_args()


# ── ANSI helpers ──────────────────────────────────────────────────────────────

RESET  = "\033[0m"
BOLD   = "\033[1m"
DIM    = "\033[2m"
CYAN   = "\033[36m"
YELLOW = "\033[33m"
RED    = "\033[31m"
GREEN  = "\033[32m"
MAGENTA = "\033[35m"


def c(text: str, *codes: str) -> str:
    if not sys.stdout.isatty():
        return text
    return "".join(codes) + text + RESET


# ── .env patcher ──────────────────────────────────────────────────────────────

def update_env(webhook_url: str, secret: str) -> None:
    if not ENV_FILE.exists():
        print(c(f"[warn] .env not found at {ENV_FILE}", YELLOW))
        return

    lines = ENV_FILE.read_text().splitlines()
    updated = {key: False for key in ("WEBHOOK_URL", "WEBHOOK_SECRET")}
    new_lines = []

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("WEBHOOK_URL=") or stripped.startswith("# WEBHOOK_URL="):
            new_lines.append(f"WEBHOOK_URL={webhook_url}")
            updated["WEBHOOK_URL"] = True
        elif stripped.startswith("WEBHOOK_SECRET=") or stripped.startswith("# WEBHOOK_SECRET="):
            new_lines.append(f"WEBHOOK_SECRET={secret}")
            updated["WEBHOOK_SECRET"] = True
        else:
            new_lines.append(line)

    # Append any keys that weren't already present
    if not updated["WEBHOOK_URL"]:
        new_lines.append(f"WEBHOOK_URL={webhook_url}")
    if not updated["WEBHOOK_SECRET"]:
        new_lines.append(f"WEBHOOK_SECRET={secret}")

    ENV_FILE.write_text("\n".join(new_lines) + "\n")
    print(c(f"[env] updated {ENV_FILE}", GREEN))
    print(c("      WEBHOOK_URL    = " + webhook_url, DIM))
    if secret:
        print(c("      WEBHOOK_SECRET = " + secret, DIM))
    print()
    print(c("Restart the orchestrator for the changes to take effect.", YELLOW))


# ── Webhook server ────────────────────────────────────────────────────────────

_pending: queue.Queue = queue.Queue()


def _verify_signature(body: bytes, sig_header: str, secret: str) -> bool:
    if not secret:
        return True  # no secret configured — skip verification
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, sig_header)


class _Handler(BaseHTTPRequestHandler):
    secret: str = ""

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length)

        sig = self.headers.get("X-Signature-SHA256", "")
        if not _verify_signature(body, sig, self.secret):
            self.send_response(401)
            self.end_headers()
            self.wfile.write(b'{"error": "invalid signature"}')
            return

        try:
            payload = json.loads(body)
        except json.JSONDecodeError:
            self.send_response(400)
            self.end_headers()
            return

        _pending.put(payload)

        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"status": "received"}')

    def log_message(self, *_):
        pass  # silence default request logging


def _start_server(port: int, secret: str) -> None:
    _Handler.secret = secret
    server = HTTPServer(("0.0.0.0", port), _Handler)
    server.serve_forever()


# ── Orchestrator API ──────────────────────────────────────────────────────────

def respond(base: str, token: str, approval_id: str, approved: bool, decided_by: str) -> None:
    headers = {"Authorization": f"Bearer {token}"}
    body = {"approved": approved, "decided_by": decided_by}
    try:
        resp = httpx.post(
            f"{base}/approvals/{approval_id}/respond",
            json=body,
            headers=headers,
            timeout=10,
        )
        if resp.status_code == 200:
            decision = c("APPROVED ✓", GREEN) if approved else c("REJECTED ✗", RED)
            print(c(f"\n[sent] {decision}", BOLD))
        else:
            print(c(f"\n[error] {resp.status_code}: {resp.text}", RED))
    except httpx.ConnectError:
        print(c(f"\n[error] Could not reach {base}", RED))


# ── Main loop ─────────────────────────────────────────────────────────────────

def main() -> None:
    args = parse_args()
    webhook_url = f"http://localhost:{args.port}/webhook"

    if args.update_env:
        update_env(webhook_url, args.secret)
        return

    print(c("Escalation approval receiver", BOLD + MAGENTA))
    print(c(f"Listening on  {webhook_url}", DIM))
    print(c(f"Orchestrator  {args.base}", DIM))
    print()
    print(c("Set in .env and restart the orchestrator:", YELLOW))
    print(c(f"  WEBHOOK_URL={webhook_url}", BOLD))
    if args.secret:
        print(c(f"  WEBHOOK_SECRET={args.secret}", BOLD))
    print()
    print(c("Or run with --update-env to patch .env automatically.", DIM))
    print(c("─" * 55, DIM))
    print(c("Waiting for approval requests…\n", DIM))

    # Start webhook server in background thread
    t = threading.Thread(target=_start_server, args=(args.port, args.secret), daemon=True)
    t.start()

    try:
        while True:
            try:
                payload = _pending.get(timeout=0.5)
            except queue.Empty:
                continue

            approval_id     = payload.get("approval_id", "?")
            session_id      = payload.get("session_id", "?")
            tool            = payload.get("tool", "?")
            args_data       = payload.get("args", {})
            policy          = payload.get("policy", {})
            risk            = payload.get("risk", policy.get("risk", "?"))
            role            = payload.get("approver_role", policy.get("approver_role", "?"))
            approval_policy = policy.get("approval_policy", "")

            print(c("─" * 55, YELLOW))
            print(c("  APPROVAL REQUEST", BOLD + YELLOW))
            print(c(f"  ID          {approval_id}", DIM))
            print(c(f"  Session     {session_id}", DIM))
            print(c(f"  Tool        ", DIM) + c(tool, BOLD + CYAN))
            print(c(f"  Args        {json.dumps(args_data, ensure_ascii=False)}", DIM))
            print(c(f"  Risk        {risk}", BOLD + RED if risk == "high" else BOLD))
            print(c(f"  Needs role  {role}", DIM))
            if approval_policy:
                print(c(f"  Policy      {approval_policy}", DIM))
            print(c("─" * 55, YELLOW))

            try:
                answer = input(c("  Approve? [y/N]: ", BOLD)).strip().lower()
            except (EOFError, KeyboardInterrupt):
                print()
                break

            approved = answer == "y"

            try:
                decided_by = input(c("  Your name / identifier: ", DIM)).strip() or "approver"
            except (EOFError, KeyboardInterrupt):
                decided_by = "approver"

            respond(args.base, args.token, approval_id, approved, decided_by)
            print()

    except KeyboardInterrupt:
        print()


if __name__ == "__main__":
    main()
