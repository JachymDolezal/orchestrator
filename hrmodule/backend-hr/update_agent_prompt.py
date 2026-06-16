#!/usr/bin/env python3
"""Update the HR agent's system prompt from docs/agent-system-prompt.md.

Usage:
    python update_agent_prompt.py
    python update_agent_prompt.py --orchestrator http://localhost:8002 --key dev-secret
"""

import argparse
import datetime
import json
import sys
import urllib.request
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("--orchestrator", default="http://localhost:8002")
parser.add_argument("--key", default="dev-secret")
args = parser.parse_args()

BASE = args.orchestrator
HEADERS = {
    "Authorization": f"Bearer {args.key}",
    "Content-Type": "application/json",
}

prompt_path = Path(__file__).parent / "docs" / "agent-system-prompt.md"
today = datetime.date.today().strftime("%d.%m.%Y")
system_prompt = prompt_path.read_text().replace("{today}", today)


def req(method, path, body=None):
    data = json.dumps(body).encode() if body else None
    r = urllib.request.Request(f"{BASE}{path}", data=data, headers=HEADERS, method=method)
    with urllib.request.urlopen(r) as resp:
        return json.loads(resp.read())


agents = req("GET", "/agents")
hr_agents = [a for a in agents if "hr" in a.get("name", "").lower() or "hr" in str(a.get("metadata", {})).lower()]

if not hr_agents:
    print("No HR agent found. Existing agents:")
    for a in agents:
        print(f"  {a['agent_id']}  {a['name']}")
    print("\nRun with: python update_agent_prompt.py --orchestrator ... --key ...")
    sys.exit(1)

if len(hr_agents) > 1:
    print("Multiple HR agents found, updating the first one:")
    for a in hr_agents:
        print(f"  {a['agent_id']}  {a['name']}")

agent = hr_agents[0]
agent_id = agent["agent_id"]
print(f"Updating agent: {agent['name']} ({agent_id})")

result = req("PUT", f"/agents/{agent_id}", {"system_prompt": system_prompt})
print(f"Done. Agent updated — prompt length: {len(system_prompt)} chars")
