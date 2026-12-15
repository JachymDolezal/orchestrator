"""Registers the demo agent and its tool policies. Safe to run again.

Runs as the `seed` service of `docker compose up`, or from the host against a
local orchestrator (the defaults). It signs in with the dev realm's
client-credentials client, whose service account is an admin.
"""

import os
import sys
import time

import httpx

TOKEN_URL = os.environ.get("KC_TOKEN_URL", "http://localhost:8080/realms/orchestrator/protocol/openid-connect/token")
ORCHESTRATOR_URL = os.environ.get("ORCHESTRATOR_URL", "http://localhost:8000").rstrip("/")
# The tool server's address as the orchestrator reaches it.
MCP_URL = os.environ.get("MCP_URL", "http://localhost:8001")
CLIENT_ID = os.environ.get("KC_AUTOMATION_CLIENT_ID", "orchestrator-automation")
CLIENT_SECRET = os.environ.get("KC_AUTOMATION_CLIENT_SECRET", "dev-automation-secret")

AGENT = {
    "name": "Invoice Assistant",
    "system_prompt": (
        "You are an AI assistant in an accounts-payable app. You help review and action vendor invoices. "
        "Always query the tools before answering questions about invoices; never guess values. "
        "Before approving, rejecting or paying an invoice, tell the user what you are about to do. "
        "Use the link field from tool results verbatim if present. "
        "When asked what you can do, name only the tools you actually have in this conversation; "
        "never list tools from memory or from this prompt. The tools you have depend on the user's roles."
    ),
    "mcp_servers": [MCP_URL],
    "allowed_roles": ["user"],  # every realm role includes user
}

# Default-deny: a tool nobody has a policy for is open to admins only.
POLICIES = {
    "list_invoices": {"allowed_roles": ["user"]},
    "list_pending_invoices": {"allowed_roles": ["user"]},
    "get_invoice": {"allowed_roles": ["user"]},
    "approve_invoice": {"allowed_roles": ["manager"]},
    "reject_invoice": {"allowed_roles": ["manager"]},
    # High risk: a manager asks, an admin decides in the admin panel.
    "process_payment": {"allowed_roles": ["manager"], "approver_role": "admin"},
    "update_vendor_bank_details": {"allowed_roles": ["manager"], "approver_role": "admin"},
}


def wait_for(client: httpx.Client, url: str, what: str, timeout: float = 120) -> None:
    deadline = time.monotonic() + timeout
    while True:
        try:
            if client.get(url).status_code < 500:
                return
        except httpx.HTTPError:
            pass
        if time.monotonic() > deadline:
            sys.exit(f"{what} did not come up at {url}")
        time.sleep(2)


def main() -> None:
    with httpx.Client(timeout=10) as client:
        wait_for(client, f"{ORCHESTRATOR_URL}/healthz", "the orchestrator")
        token = client.post(TOKEN_URL, data={
            "grant_type": "client_credentials", "client_id": CLIENT_ID, "client_secret": CLIENT_SECRET,
        })
        token.raise_for_status()
        client.headers["Authorization"] = f"Bearer {token.json()['access_token']}"

        agents = client.get(f"{ORCHESTRATOR_URL}/agents")
        agents.raise_for_status()
        existing = next((a for a in agents.json() if a["name"] == AGENT["name"]), None)
        if existing:
            r = client.put(f"{ORCHESTRATOR_URL}/agents/{existing['agent_id']}", json=AGENT)
        else:
            r = client.post(f"{ORCHESTRATOR_URL}/agents", json=AGENT)
        r.raise_for_status()
        print(f"agent {AGENT['name']!r}: {r.json()['agent_id']}")

        # The tool server may still be starting; a policy is accepted only for a tool it offers.
        for tool, policy in POLICIES.items():
            for attempt in range(30):
                r = client.put(f"{ORCHESTRATOR_URL}/tool-policies/{tool}", params={"server": MCP_URL}, json=policy)
                if r.status_code != 404:
                    break
                client.post(f"{ORCHESTRATOR_URL}/agents/tools/reload", json={"mcp_urls": [MCP_URL]})
                time.sleep(2)
            r.raise_for_status()
            print(f"policy {tool}: {policy}")


if __name__ == "__main__":
    main()
