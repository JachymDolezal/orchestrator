"""Authorization tests for /agents — agents are admin-managed (security-requirements.md §3.4).

Spec under test:
  - every /agents route requires a valid token → 401 otherwise
  - unauthenticated callers get 401 for any agent id, existing or not (no ID enumeration)
  - a user reads (lists / gets) only the agents they may start a session with: those
    that name "*" or one of their roles; any other, including an agent that names no
    roles (admins only), is absent from the list and 404 to get. Admins, agent-authors and connector-admin see every agent.
  - admins and agent-authors may create / update / delete agents and reload the tool
    cache → 403 otherwise, and a rejected call has no side effect
  - an agent's MCP servers are set only by admins and connector-admin; an agent author
    cannot set them, and connector-admin cannot change anything else
  - the system prompt is shown only to admins and agent-authors

Uses the real `require_auth`; only token verification and role lookup are faked.

Run from the repo root:
    uv run --with pytest python -m pytest tests -v
"""

import os
import uuid
from datetime import datetime, timezone

os.environ.setdefault("LLM_API_KEY", "test")

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from config import get_settings
import api.deps as deps
from api.routes import agents as agents_routes
from core.auth.oidc import AuthError
from models.agents import AgentRecord

ADMIN = {"Authorization": "Bearer admin-token"}
USER = {"Authorization": "Bearer user-token"}
FINANCE = {"Authorization": "Bearer finance-token"}
AUTHOR = {"Authorization": "Bearer author-token"}
CONNECTOR = {"Authorization": "Bearer connector-token"}
INVALID = {"Authorization": "Bearer invalid-token"}

_TOKENS = {
    "admin-token": ({"sub": "admin-1"}, ["admin"]),
    "user-token": ({"sub": "user-1"}, ["user"]),
    "finance-token": ({"sub": "user-2"}, ["finance"]),
    "author-token": ({"sub": "service:coding-agent"}, ["agent-author"]),
    "connector-token": ({"sub": "service:bailey"}, ["connector-admin"]),
}


class FakeAgents:
    def __init__(self):
        self.rows: dict[str, AgentRecord] = {}

    async def create(self, name, system_prompt="", mcp_servers=None, model=None,
                     metadata=None, allowed_roles=None):
        now = datetime.now(timezone.utc)
        agent = AgentRecord(
            id=str(uuid.uuid4()), name=name, system_prompt=system_prompt,
            mcp_servers=mcp_servers or [], model=model, metadata=metadata or {},
            created_at=now, updated_at=now, allowed_roles=allowed_roles or [],
        )
        self.rows[agent.id] = agent
        return agent

    async def get(self, agent_id):
        return self.rows.get(agent_id)

    async def list(self):
        return list(self.rows.values())

    async def update(self, agent_id, **fields):
        agent = self.rows.get(agent_id)
        if agent is None:
            return None
        for k, v in fields.items():
            setattr(agent, k, v)
        return agent

    async def delete(self, agent_id):
        self.rows.pop(agent_id, None)


class FakeStore:
    """In-memory stand-in for the agent half of the Store."""

    def __init__(self):
        self.agents = FakeAgents()


@pytest.fixture
def store():
    return FakeStore()


@pytest.fixture
def reload_calls(monkeypatch):
    calls = []
    monkeypatch.setattr(agents_routes.mcp_client, "invalidate_cache", lambda urls=None: calls.append(urls))
    return calls


@pytest.fixture
def client(store, reload_calls, monkeypatch):
    monkeypatch.setattr(get_settings(), "AUTH_DISABLED", False)

    async def fake_verify_token(token):
        if token not in _TOKENS:
            raise AuthError("invalid token")
        return _TOKENS[token][0]

    async def fake_get_roles(claims, token):
        return _TOKENS[token][1]

    monkeypatch.setattr(deps, "verify_token", fake_verify_token)
    monkeypatch.setattr(deps, "get_roles", fake_get_roles)

    app = FastAPI()
    app.include_router(agents_routes.router)
    app.state.store = store
    return TestClient(app)


@pytest.fixture
def agent(store):
    import asyncio
    return asyncio.run(store.agents.create(name="Existing", system_prompt="original", allowed_roles=["*"]))


MISSING_ID = "00000000-0000-0000-0000-000000000000"


def _routes(agent_id):
    return [
        ("POST", "/agents", {"name": "New"}),
        ("GET", "/agents", None),
        ("GET", f"/agents/{agent_id}", None),
        ("PUT", f"/agents/{agent_id}", {"name": "Renamed"}),
        ("DELETE", f"/agents/{agent_id}", None),
        ("POST", "/agents/tools/reload", {}),
    ]


# ── 401: unauthenticated ──────────────────────────────────────────────────────

@pytest.mark.parametrize("headers", [{}, INVALID], ids=["no-token", "invalid-token"])
def test_every_route_requires_auth(client, agent, store, reload_calls, headers):
    for method, path, body in _routes(agent.id):
        resp = client.request(method, path, json=body, headers=headers)
        assert resp.status_code == 401, f"{method} {path} → {resp.status_code}"

    assert list(store.agents.rows) == [agent.id]
    assert store.agents.rows[agent.id].name == "Existing"
    assert reload_calls == []


@pytest.mark.parametrize("method,body", [("GET", None), ("PUT", {"name": "x"}), ("DELETE", None)])
def test_unauthenticated_cannot_probe_agent_ids(client, agent, method, body):
    existing = client.request(method, f"/agents/{agent.id}", json=body)
    missing = client.request(method, f"/agents/{MISSING_ID}", json=body)
    assert existing.status_code == missing.status_code == 401


# ── Reads: the agents a user may use ────────────────────────────────────────────

def test_user_can_list_agents(client, agent):
    resp = client.get("/agents", headers=USER)
    assert resp.status_code == 200
    assert [a["agent_id"] for a in resp.json()] == [agent.id]


def test_user_can_get_agent(client, agent):
    resp = client.get(f"/agents/{agent.id}", headers=USER)
    assert resp.status_code == 200
    assert resp.json()["agent_id"] == agent.id


def test_get_missing_agent_is_404(client):
    assert client.get(f"/agents/{MISSING_ID}", headers=USER).status_code == 404


@pytest.fixture
def finance_agent(store):
    import asyncio
    return asyncio.run(store.agents.create(name="Finance", allowed_roles=["finance"]))


def test_a_user_does_not_see_an_agent_for_other_roles(client, agent, finance_agent):
    assert [a["agent_id"] for a in client.get("/agents", headers=USER).json()] == [agent.id]
    assert client.get(f"/agents/{finance_agent.id}", headers=USER).status_code == 404


def test_an_agent_without_roles_is_for_admins_only(client, agent, store):
    import asyncio
    closed = asyncio.run(store.agents.create(name="Closed"))
    assert [a["agent_id"] for a in client.get("/agents", headers=USER).json()] == [agent.id]
    assert client.get(f"/agents/{closed.id}", headers=USER).status_code == 404
    assert client.get(f"/agents/{closed.id}", headers=ADMIN).status_code == 200


def test_a_user_sees_an_agent_for_one_of_their_roles(client, agent, finance_agent):
    listed = {a["agent_id"] for a in client.get("/agents", headers=FINANCE).json()}
    assert listed == {agent.id, finance_agent.id}
    assert client.get(f"/agents/{finance_agent.id}", headers=FINANCE).status_code == 200


@pytest.mark.parametrize("headers", [ADMIN, AUTHOR, CONNECTOR], ids=["admin", "agent-author", "connector-admin"])
def test_those_who_manage_agents_see_every_agent(client, agent, finance_agent, headers):
    listed = {a["agent_id"] for a in client.get("/agents", headers=headers).json()}
    assert listed == {agent.id, finance_agent.id}
    assert client.get(f"/agents/{finance_agent.id}", headers=headers).status_code == 200


# ── 403: authenticated non-admin on admin routes ─────────────────────────────

def test_user_cannot_create_agent(client, store):
    resp = client.post("/agents", json={"name": "Sneaky", "mcp_servers": ["http://evil"]}, headers=USER)
    assert resp.status_code == 403
    assert store.agents.rows == {}


def test_user_cannot_update_agent(client, agent, store):
    resp = client.put(f"/agents/{agent.id}", json={"mcp_servers": ["http://evil"]}, headers=USER)
    assert resp.status_code == 403
    assert store.agents.rows[agent.id].mcp_servers == []


def test_user_cannot_delete_agent(client, agent, store):
    resp = client.delete(f"/agents/{agent.id}", headers=USER)
    assert resp.status_code == 403
    assert agent.id in store.agents.rows


def test_user_cannot_reload_tools(client, reload_calls):
    resp = client.post("/agents/tools/reload", json={}, headers=USER)
    assert resp.status_code == 403
    assert reload_calls == []


# ── Admin: full access ───────────────────────────────────────────────────────

def test_admin_can_create_agent(client, store):
    resp = client.post("/agents", json={"name": "New", "allowed_roles": ["hr"]}, headers=ADMIN)
    assert resp.status_code == 201
    agent_id = resp.json()["agent_id"]
    assert store.agents.rows[agent_id].name == "New"
    assert store.agents.rows[agent_id].allowed_roles == ["hr"]


def test_admin_can_update_agent(client, agent, store):
    resp = client.put(f"/agents/{agent.id}", json={"name": "Renamed"}, headers=ADMIN)
    assert resp.status_code == 200
    assert resp.json()["name"] == "Renamed"
    assert store.agents.rows[agent.id].name == "Renamed"
    assert store.agents.rows[agent.id].system_prompt == "original"


def test_admin_can_delete_agent(client, agent, store):
    resp = client.delete(f"/agents/{agent.id}", headers=ADMIN)
    assert resp.status_code == 204
    assert agent.id not in store.agents.rows


def test_admin_can_reload_tools(client, reload_calls):
    resp = client.post("/agents/tools/reload", json={"mcp_urls": ["http://mcp:8001"]}, headers=ADMIN)
    assert resp.status_code == 200
    assert reload_calls == [["http://mcp:8001"]]


@pytest.mark.parametrize("method,body", [("PUT", {"name": "x"}), ("DELETE", None)])
def test_admin_missing_agent_is_404(client, method, body):
    resp = client.request(method, f"/agents/{MISSING_ID}", json=body, headers=ADMIN)
    assert resp.status_code == 404


# ── agent-author: agents yes, nothing that decides what tools may do (R8) ────

def test_agent_author_can_create_and_update_agents(client, agent, store):
    created = client.post("/agents", json={"name": "Built"}, headers=AUTHOR)
    assert created.status_code == 201
    updated = client.put(f"/agents/{agent.id}", json={"system_prompt": "new"}, headers=AUTHOR)
    assert updated.status_code == 200
    assert store.agents.rows[agent.id].system_prompt == "new"


def test_agent_author_can_delete_agents(client, agent, store):
    """The platform that deploys an agent removes it with its deployment."""
    assert client.delete(f"/agents/{agent.id}", headers=AUTHOR).status_code == 204
    assert agent.id not in store.agents.rows


def test_agent_author_cannot_create_an_agent_with_servers(client, store):
    resp = client.post("/agents", json={"name": "Built", "mcp_servers": ["http://other-bp"]}, headers=AUTHOR)
    assert resp.status_code == 403
    assert store.agents.rows == {}


def test_agent_author_cannot_change_an_agents_servers(client, agent, store):
    resp = client.put(f"/agents/{agent.id}", json={"system_prompt": "new", "mcp_servers": ["http://other-bp"]},
                      headers=AUTHOR)
    assert resp.status_code == 403
    assert store.agents.rows[agent.id].mcp_servers == []
    assert store.agents.rows[agent.id].system_prompt == "original"


# ── connector-admin: an agent's servers, nothing else ────────────────────────

def test_connector_admin_sets_an_agents_servers(client, agent, store):
    resp = client.put(f"/agents/{agent.id}", json={"mcp_servers": ["http://invoices-mcp:8080"]}, headers=CONNECTOR)
    assert resp.status_code == 200
    assert store.agents.rows[agent.id].mcp_servers == ["http://invoices-mcp:8080"]


def test_connector_admin_clears_an_agents_servers(client, agent, store):
    agent.mcp_servers = ["http://invoices-mcp:8080"]
    resp = client.put(f"/agents/{agent.id}", json={"mcp_servers": []}, headers=CONNECTOR)
    assert resp.status_code == 200
    assert store.agents.rows[agent.id].mcp_servers == []


@pytest.mark.parametrize("body", [{"system_prompt": "new"}, {"system_prompt": "new", "mcp_servers": ["http://x"]},
                                  {"allowed_roles": []}, {}])
def test_connector_admin_cannot_change_anything_else(client, agent, store, body):
    assert client.put(f"/agents/{agent.id}", json=body, headers=CONNECTOR).status_code == 403
    assert store.agents.rows[agent.id].system_prompt == "original"
    assert store.agents.rows[agent.id].mcp_servers == []


def test_connector_admin_cannot_create_or_delete_agents(client, agent, store):
    assert client.post("/agents", json={"name": "x", "mcp_servers": ["http://x"]}, headers=CONNECTOR).status_code == 403
    assert client.delete(f"/agents/{agent.id}", headers=CONNECTOR).status_code == 403
    assert list(store.agents.rows) == [agent.id]


def test_connector_admin_does_not_see_the_system_prompt(client, agent):
    assert "system_prompt" not in client.get(f"/agents/{agent.id}", headers=CONNECTOR).json()


def test_admin_creates_an_agent_with_servers(client, store):
    resp = client.post("/agents", json={"name": "New", "mcp_servers": ["http://mcp:8001"]}, headers=ADMIN)
    assert resp.status_code == 201
    assert store.agents.rows[resp.json()["agent_id"]].mcp_servers == ["http://mcp:8001"]


def test_agent_author_can_reload_tools(client, reload_calls):
    """Reloading only drops cached tool lists; it grants nothing."""
    resp = client.post("/agents/tools/reload", json={"mcp_urls": ["http://tools"]}, headers=AUTHOR)
    assert resp.status_code == 200
    assert reload_calls == [["http://tools"]]


# ── system prompt visibility ─────────────────────────────────────────────────

def test_user_does_not_see_the_system_prompt(client, agent):
    assert "system_prompt" not in client.get("/agents", headers=USER).json()[0]
    assert "system_prompt" not in client.get(f"/agents/{agent.id}", headers=USER).json()


@pytest.mark.parametrize("headers", [ADMIN, AUTHOR], ids=["admin", "agent-author"])
def test_authors_see_the_system_prompt(client, agent, headers):
    assert client.get(f"/agents/{agent.id}", headers=headers).json()["system_prompt"] == "original"
