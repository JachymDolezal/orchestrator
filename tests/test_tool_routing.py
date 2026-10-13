"""Tool routing tests — the session decides which MCP server a tool call goes to.

Spec under test:
  - call_tool connects to the URL it is given, never a default server
  - the global tool_name → url map (_tool_origin) is gone from the client
  - a session resolves a tool to the server that exposes it, not to mcp_servers[0]
  - two sessions with the same tool name on different servers each get their own server
  - a cache hit does not refetch; a miss re-lists the session's servers (picks up new tools)
  - an unknown tool raises after re-listing, never falls back to a default server
  - two of a session's servers exposing the same tool name → error
  - the server list is live: a server removed from the session is no longer used
  - restart path of /approvals/{id}/respond calls the tool on the session's server,
    with the original requester's identity
  - restart path on a busy session → 409, nothing persisted, tool not called

Assumed API (rename here if yours differs):
  - await session.resolve_tool_url(name) -> url
  - await mcp_client.call_tool(url, name, args, user_id=..., roles=...)

The network is faked at the transport boundary (_fetch_tools_from_url,
streamablehttp_client, ClientSession), so the real client code runs.

Run from the repo root:
    uv run --with pytest python -m pytest tests -v
"""

import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone

os.environ.setdefault("LITELLM_API_KEY", "test")
os.environ.setdefault("MCP_IDENTITY_SECRET", "test")

import asyncio

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import api.deps as deps
from api.routes import approvals as approvals_routes
from core.mcp import client as mcp_client
from core.session import Session
from models.approvals import ApprovalRecord, ApprovalStatus

SERVER_A = "http://server-a"
SERVER_B = "http://server-b"
SESSION_ID = "session-1"
MANAGER = {"Authorization": "Bearer manager-token"}


def resolve(session, name):
    return asyncio.run(session.resolve_tool_url(name))


def assert_resolve_fails(session, name):
    method = session.resolve_tool_url  # outside raises: a missing method must fail, not pass
    with pytest.raises(Exception):
        asyncio.run(method(name))


# ── Fake MCP network ─────────────────────────────────────────────────────────

class FakeNetwork:
    """Which tools each server exposes, plus a log of what the client did."""

    def __init__(self):
        self.servers: dict[str, list[str]] = {}
        self.fetches: list[str] = []
        self.connections: list[tuple[str, dict | None]] = []  # (url, headers)
        self.calls: list[tuple[str, dict]] = []               # (tool, args)

    async def fetch_tools(self, url):
        self.fetches.append(url)
        names = self.servers.get(url, [])
        tools = [{"type": "function", "function": {"name": n, "description": "", "parameters": {}}} for n in names]
        return tools, {n: {"risk": "low", "restricted": False} for n in names}

    def transport(self):
        net = self

        @asynccontextmanager
        async def streamablehttp_client(url, headers=None, **_):
            net.connections.append((url, headers))
            yield None, None, None

        class Text:
            def __init__(self, text):
                self.text = text

        class Result:
            def __init__(self, text):
                self.content = [Text(text)]

        class ClientSession:
            def __init__(self, *_):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *_):
                return False

            async def initialize(self):
                pass

            async def call_tool(self, name, args):
                net.calls.append((name, args))
                return Result(f"ok:{name}")

        return streamablehttp_client, ClientSession


@pytest.fixture
def net(monkeypatch):
    net = FakeNetwork()
    monkeypatch.setattr(mcp_client, "_fetch_tools_from_url", net.fetch_tools)
    fake_client, fake_session = net.transport()
    monkeypatch.setattr(mcp_client, "streamablehttp_client", fake_client)
    monkeypatch.setattr(mcp_client, "ClientSession", fake_session)
    # The per-URL caches are global; start every test cold.
    monkeypatch.setattr(mcp_client, "_tools_cache", {})
    monkeypatch.setattr(mcp_client, "_policy_cache", {})
    return net


def make_session(servers, session_id=SESSION_ID):
    session = Session(session_id)
    session.user_id = "user-1"
    session.roles = ["user"]
    session.mcp_servers = list(servers)
    return session


# ── Client ───────────────────────────────────────────────────────────────────

def test_call_tool_connects_to_given_url(net):
    """Cold cache: the old code fell back to settings.MCP_SERVER_URL here."""
    result = asyncio.run(mcp_client.call_tool(SERVER_B, "delete_record", {"record_id": "1"}))

    assert [url for url, _ in net.connections] == [f"{SERVER_B}/mcp"]
    assert net.calls == [("delete_record", {"record_id": "1"})]
    assert result == "ok:delete_record"


def test_global_tool_origin_removed():
    assert not hasattr(mcp_client, "_tool_origin")


# ── Session resolution ───────────────────────────────────────────────────────

def test_resolves_tool_on_second_server(net):
    """The old fallback picked mcp_servers[0] regardless of where the tool lived."""
    net.servers = {SERVER_A: ["list_records"], SERVER_B: ["delete_record"]}
    session = make_session([SERVER_A, SERVER_B])

    assert resolve(session, "delete_record") == SERVER_B


def test_same_tool_name_in_two_sessions_routes_per_session(net):
    """The old global map was last-listed-wins across agents."""
    net.servers = {SERVER_A: ["search"], SERVER_B: ["search"]}
    session_a = make_session([SERVER_A], "session-a")
    session_b = make_session([SERVER_B], "session-b")

    assert resolve(session_a, "search") == SERVER_A
    assert resolve(session_b, "search") == SERVER_B
    assert resolve(session_a, "search") == SERVER_A  # b's listing must not overwrite a's


def test_cache_hit_does_not_refetch(net):
    net.servers = {SERVER_A: ["list_records"]}
    session = make_session([SERVER_A])

    resolve(session, "list_records")
    resolve(session, "list_records")

    assert net.fetches == [SERVER_A]


def test_miss_relists_and_finds_new_tool(net):
    """A miss must refetch, not just re-read the global per-URL cache."""
    net.servers = {SERVER_A: ["list_records"]}
    session = make_session([SERVER_A])
    resolve(session, "list_records")

    net.servers[SERVER_A].append("export_records")

    assert resolve(session, "export_records") == SERVER_A


def test_unknown_tool_raises(net, monkeypatch):
    net.servers = {SERVER_A: ["list_records"]}
    monkeypatch.setattr(mcp_client.settings, "MCP_SERVER_URL", "http://default")
    session = make_session([SERVER_A])

    assert_resolve_fails(session, "drop_database")
    assert not any("default" in url for url, _ in net.connections)


def test_collision_within_session_raises(net):
    net.servers = {SERVER_A: ["search"], SERVER_B: ["search"]}
    session = make_session([SERVER_A, SERVER_B])

    assert_resolve_fails(session, "search")


def test_removed_server_is_not_used(net):
    """Live server list: a cached entry for a dropped server must not be returned."""
    net.servers = {SERVER_A: ["delete_record"], SERVER_B: ["list_records"]}
    session = make_session([SERVER_A, SERVER_B])
    assert resolve(session, "delete_record") == SERVER_A

    session.mcp_servers = [SERVER_B]

    assert_resolve_fails(session, "delete_record")


# ── Restart path of /approvals/{id}/respond ──────────────────────────────────

class FakeStore:
    def __init__(self):
        self.sessions: dict[str, Session] = {}
        self.approvals: dict[str, ApprovalRecord] = {}
        self.resolved: list[str] = []
        self.messages: list = []

    async def get_session(self, session_id):
        return self.sessions.get(session_id)

    async def get_approval(self, approval_id):
        return self.approvals.get(approval_id)

    async def resolve_approval(self, approval_id, approved, decided_by, patched_args=None):
        self.resolved.append(approval_id)
        approval = self.approvals[approval_id]
        approval.status = ApprovalStatus.approved if approved else ApprovalStatus.rejected
        approval.decided_by = decided_by
        return approval

    async def add_message(self, session_id, message):
        self.messages.append(message)


class FakeEngine:
    def __init__(self):
        self.resumed: list[str] = []

    async def resume(self, session, store):
        self.resumed.append(session.session_id)


@pytest.fixture
def store():
    store = FakeStore()
    store.approvals["appr-1"] = ApprovalRecord(
        id="appr-1", session_id=SESSION_ID, call_id="call-1",
        tool_name="delete_record", tool_args={"record_id": "1"}, risk="high",
        approver_role="manager", status=ApprovalStatus.pending,
        created_at=datetime.now(timezone.utc), user_id="user-1", roles=["user"],
    )
    return store


@pytest.fixture
def engine():
    return FakeEngine()


@pytest.fixture
def api(store, engine, monkeypatch):
    monkeypatch.setattr(deps.settings, "AUTH_DISABLED", False)

    async def fake_verify_token(token):
        return {"sub": "manager-1"}

    async def fake_get_roles(claims, token):
        return ["manager"]

    monkeypatch.setattr(deps, "verify_token", fake_verify_token)
    monkeypatch.setattr(deps, "get_roles", fake_get_roles)
    # Identity assertion = requester's user_id, so the test can read it back.
    monkeypatch.setattr(mcp_client.identity, "mint_identity_assertion", lambda user_id, roles: user_id)

    app = FastAPI()
    app.include_router(approvals_routes.router)
    app.state.store = store
    app.dependency_overrides[deps.get_engine] = lambda: engine
    return TestClient(app)


def test_restart_path_calls_tool_on_session_server(api, net, store, engine):
    """No live approval_record = server restarted; the tool lives on the 2nd server."""
    net.servers = {SERVER_A: ["list_records"], SERVER_B: ["delete_record"]}
    store.sessions[SESSION_ID] = make_session([SERVER_A, SERVER_B])

    r = api.post("/approvals/appr-1/respond", json={"approved": True, "decided_by": None}, headers=MANAGER)

    assert r.status_code == 200
    assert len(net.connections) == 1
    url, headers = net.connections[0]
    assert url == f"{SERVER_B}/mcp"
    assert headers[mcp_client.identity.IDENTITY_HEADER] == "user-1"  # requester, not manager-1
    assert net.calls == [("delete_record", {"record_id": "1"})]
    assert engine.resumed == [SESSION_ID]


def test_restart_path_busy_session_conflicts(api, net, store, engine):
    net.servers = {SERVER_B: ["delete_record"]}
    session = make_session([SERVER_B])
    session.agent_task = type("Running", (), {"done": lambda self: False})()
    store.sessions[SESSION_ID] = session

    r = api.post("/approvals/appr-1/respond", json={"approved": True, "decided_by": None}, headers=MANAGER)

    assert r.status_code == 409
    assert store.resolved == []
    assert store.messages == []
    assert net.calls == []
    assert engine.resumed == []
