"""Tool routing tests — which MCP server a tool call goes to.

The client lists each server's tools once (cached per URL) and remembers which
server a tool came from. A call is routed to that server, and only if it is one
of the session's servers (`mcp_urls`).

Spec under test:
  - a call goes to the server that listed the tool, not to the first server
  - the call carries the requester's identity header
  - a cold cache (e.g. after a restart) lists the session's servers to find the tool
  - a tool listed by a server outside the session's servers is refused
  - an unknown tool raises, and never falls back to the default MCP_SERVER_URL
  - a cache hit does not refetch; a new tool appears after the cache is invalidated
  - invalidating one server drops its tools' routes, other servers keep theirs
  - an unreachable server is skipped (and not cached), the other servers still work
  - no servers and no default → no tools, no error
  - the same tool name on two agents' servers routes per session   (known gap: xfail)
  - restart path of /approvals/{id}/respond calls the tool on the session's server,
    with the original requester's identity
  - restart path on a busy session → 409, nothing persisted, tool not called

The network is faked at the transport boundary (_fetch_tools_from_url,
streamablehttp_client, ClientSession), so the real routing code runs.

Run from the repo root:
    uv run --with pytest python -m pytest tests -v
"""

import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone

os.environ.setdefault("LLM_API_KEY", "test")

import asyncio

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from config import get_settings
import api.deps as deps
from api.routes import approvals as approvals_routes
from core.mcp import client as client_module
from core.mcp import identity
from core.mcp.client import mcp_client
from core.session import Session
from models.approvals import ApprovalRecord, ApprovalStatus
from models.tool_policy import ToolPolicyRecord

SERVER_A = "http://server-a"
SERVER_B = "http://server-b"
DEFAULT = "http://default"
SESSION_ID = "session-1"
MANAGER = {"Authorization": "Bearer manager-token"}


# ── Fake MCP network ─────────────────────────────────────────────────────────

class FakeNetwork:
    """Which tools each server exposes, plus a log of what the client did."""

    def __init__(self):
        self.servers: dict[str, list[str]] = {}
        self.down: set[str] = set()
        self.fetches: list[str] = []
        self.connections: list[tuple[str, dict | None]] = []  # (url, headers)
        self.calls: list[tuple[str, dict]] = []               # (tool, args)

    async def fetch_tools(self, url):
        self.fetches.append(url)
        if url in self.down:
            raise ConnectionError(f"{url} unreachable")
        names = self.servers.get(url, [])
        tools = [{"type": "function", "function": {"name": n, "description": "", "parameters": {}}}
                 for n in names]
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
    monkeypatch.setattr(client_module, "streamablehttp_client", fake_client)
    monkeypatch.setattr(client_module, "ClientSession", fake_session)
    # The client is a process-wide singleton: start every test with cold caches
    # and no default server.
    monkeypatch.setattr(mcp_client, "_tools_cache", {})
    monkeypatch.setattr(mcp_client, "_policy_cache", {})
    monkeypatch.setattr(mcp_client.settings, "MCP_SERVER_URL", "")
    # Identity assertion = the user_id, so a test can read back whose it is.
    monkeypatch.setattr(identity, "mint_identity_assertion", lambda user_id, roles, audience: user_id)
    return net


def call(name, mcp_urls, args=None, user_id="user-1"):
    return asyncio.run(mcp_client.call_tool(name, args or {}, mcp_urls, user_id=user_id, roles=["user"]))


def listing(mcp_urls):
    tools, _ = asyncio.run(mcp_client.list_tools(mcp_urls))
    return sorted(t["function"]["name"] for t in tools)


def make_session(servers, session_id=SESSION_ID):
    session = Session(session_id)
    session.user_id = "user-1"
    session.roles = ["user"]
    session.mcp_servers = list(servers)
    return session


# ── Routing ──────────────────────────────────────────────────────────────────

def test_call_goes_to_the_server_that_lists_the_tool(net):
    """Not to mcp_urls[0]: the tool lives on the second server."""
    net.servers = {SERVER_A: ["list_records"], SERVER_B: ["delete_record"]}
    listing([SERVER_A, SERVER_B])

    result = call("delete_record", [SERVER_A, SERVER_B], {"record_id": "1"})

    assert result == "ok:delete_record"
    assert net.connections == [(f"{SERVER_B}/mcp", {identity.IDENTITY_HEADER: "user-1"})]
    assert net.calls == [("delete_record", {"record_id": "1"})]


def test_cold_cache_lists_the_sessions_servers(net):
    """After a restart nothing is cached: the call itself finds the tool."""
    net.servers = {SERVER_A: ["list_records"], SERVER_B: ["delete_record"]}

    assert call("delete_record", [SERVER_A, SERVER_B]) == "ok:delete_record"
    assert sorted(net.fetches) == [SERVER_A, SERVER_B]
    assert [url for url, _ in net.connections] == [f"{SERVER_B}/mcp"]


def test_tool_from_another_server_is_refused(net):
    """A tool listed for another agent's server cannot be called from this session."""
    net.servers = {SERVER_A: ["list_records"], SERVER_B: ["delete_record"]}
    listing([SERVER_B])  # another agent's session listed SERVER_B

    with pytest.raises(LookupError):
        call("delete_record", [SERVER_A])
    assert net.calls == []


def test_a_resolved_server_outside_the_session_is_refused(net):
    """An approved call names its server; it must still be one of the session's."""
    net.servers = {SERVER_A: ["list_records"], SERVER_B: ["delete_record"]}
    listing([SERVER_A, SERVER_B])

    with pytest.raises(PermissionError):
        asyncio.run(mcp_client.call_tool("delete_record", {}, [SERVER_A], server=SERVER_B))
    assert net.calls == []


def test_unknown_tool_raises_and_never_uses_the_default_server(net, monkeypatch):
    net.servers = {SERVER_A: ["list_records"], DEFAULT: ["drop_database"]}
    monkeypatch.setattr(mcp_client.settings, "MCP_SERVER_URL", DEFAULT)

    with pytest.raises(LookupError):
        call("drop_database", [SERVER_A])
    assert DEFAULT not in net.fetches
    assert net.connections == []


# ── Cache ────────────────────────────────────────────────────────────────────

def test_cache_hit_does_not_refetch(net):
    net.servers = {SERVER_A: ["list_records"]}

    listing([SERVER_A])
    listing([SERVER_A])
    call("list_records", [SERVER_A])

    assert net.fetches == [SERVER_A]


def test_new_tool_appears_after_invalidation(net):
    """The listing is cached until a reload (POST /agents/tools/reload)."""
    net.servers = {SERVER_A: ["list_records"]}
    listing([SERVER_A])
    net.servers[SERVER_A].append("export_records")

    with pytest.raises(LookupError):
        call("export_records", [SERVER_A])

    mcp_client.invalidate_cache([SERVER_A])

    assert call("export_records", [SERVER_A]) == "ok:export_records"


def test_invalidating_one_server_keeps_the_others(net):
    net.servers = {SERVER_A: ["list_records"], SERVER_B: ["delete_record"]}
    listing([SERVER_A, SERVER_B])

    mcp_client.invalidate_cache([SERVER_A])

    assert mcp_client.declared_policy(SERVER_A, "list_records") is None
    assert mcp_client.declared_policy(SERVER_B, "delete_record") == {"risk": "low", "restricted": False}


def test_unreachable_server_is_skipped_and_retried(net):
    net.servers = {SERVER_A: ["list_records"], SERVER_B: ["delete_record"]}
    net.down = {SERVER_A}

    assert listing([SERVER_A, SERVER_B]) == ["delete_record"]
    assert call("delete_record", [SERVER_A, SERVER_B]) == "ok:delete_record"

    net.down = set()  # back up: not cached as empty, so it is fetched again
    assert listing([SERVER_A, SERVER_B]) == ["delete_record", "list_records"]


def test_no_servers_and_no_default_means_no_tools(net):
    assert asyncio.run(mcp_client.list_tools([])) == ([], {})
    assert net.fetches == []


def test_same_tool_name_on_two_agents_routes_per_session(net):
    """Tools are (server, name): another agent listing a same-named tool does
    not move this session's calls to its server."""
    net.servers = {SERVER_A: ["search"], SERVER_B: ["search"]}
    listing([SERVER_A])
    listing([SERVER_B])  # another agent's session lists the same tool name

    call("search", [SERVER_A])

    assert [url for url, _ in net.connections] == [f"{SERVER_A}/mcp"]


# ── Restart path of /approvals/{id}/respond ──────────────────────────────────

class FakeSessions:
    def __init__(self):
        self.rows: dict[str, Session] = {}
        self.messages: list = []

    async def get(self, session_id):
        return self.rows.get(session_id)

    async def add_message(self, session_id, message):
        self.messages.append(message)


class FakeApprovals:
    def __init__(self):
        self.rows: dict[str, ApprovalRecord] = {}
        self.resolved: list[str] = []

    async def get(self, approval_id):
        return self.rows.get(approval_id)

    async def resolve(self, approval_id, approved, decided_by, patched_args=None):
        self.resolved.append(approval_id)
        approval = self.rows[approval_id]
        if approval.status != ApprovalStatus.pending:
            return False
        approval.status = ApprovalStatus.approved if approved else ApprovalStatus.rejected
        approval.decided_by = decided_by
        return True


class FakeToolPolicies:
    def __init__(self):
        self.rows = {"delete_record": ToolPolicyRecord(
            tool_name="delete_record", allowed_roles=["user"], approver_role="manager")}

    async def get(self, server, tool_name):
        # delete_record's policy is for SERVER_B, where it is served.
        return self.rows.get(tool_name) if server == SERVER_B else None


class FakeStore:
    def __init__(self):
        self.sessions = FakeSessions()
        self.approvals = FakeApprovals()
        self.tool_policies = FakeToolPolicies()


class FakeEngine:
    def __init__(self):
        self.resumed: list[str] = []

    async def resume(self, session, store):
        self.resumed.append(session.session_id)


@pytest.fixture
def store():
    store = FakeStore()
    store.approvals.rows["appr-1"] = ApprovalRecord(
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
    monkeypatch.setattr(get_settings(), "AUTH_DISABLED", False)
    monkeypatch.setattr(get_settings(), "SERVICE_TOKENS", {})

    async def fake_verify_token(token):
        return {"sub": "manager-1"}

    async def fake_get_roles(claims, token):
        return ["manager"]

    monkeypatch.setattr(deps, "verify_token", fake_verify_token)
    monkeypatch.setattr(deps, "get_roles", fake_get_roles)

    app = FastAPI()
    app.include_router(approvals_routes.router)
    app.state.store = store
    app.dependency_overrides[deps.get_engine] = lambda: engine
    return TestClient(app)


def test_restart_path_calls_tool_on_session_server(api, net, store, engine):
    """No live approval record = the server restarted, so the cache is cold.
    The tool lives on the session's second server."""
    net.servers = {SERVER_A: ["list_records"], SERVER_B: ["delete_record"]}
    store.sessions.rows[SESSION_ID] = make_session([SERVER_A, SERVER_B])

    r = api.post("/approvals/appr-1/respond", json={"approved": True, "decided_by": None}, headers=MANAGER)

    assert r.status_code == 200
    assert net.connections == [(f"{SERVER_B}/mcp", {identity.IDENTITY_HEADER: "user-1"})]  # requester, not manager-1
    assert net.calls == [("delete_record", {"record_id": "1"})]
    assert store.sessions.messages[-1].content == "ok:delete_record"
    assert engine.resumed == [SESSION_ID]


def test_restart_path_busy_session_conflicts(api, net, store, engine):
    net.servers = {SERVER_B: ["delete_record"]}
    session = make_session([SERVER_B])
    session.agent_task = type("Running", (), {"done": lambda self: False})()
    store.sessions.rows[SESSION_ID] = session

    r = api.post("/approvals/appr-1/respond", json={"approved": True, "decided_by": None}, headers=MANAGER)

    assert r.status_code == 409
    assert store.approvals.resolved == []
    assert store.sessions.messages == []
    assert net.calls == []
    assert engine.resumed == []


def test_restart_path_request_withdrawn_mid_decision_does_not_run(api, net, store, engine, monkeypatch):
    """The requester withdraws while the approver's /respond is between its
    status check and its write. The withdrawal wins: the approver gets 409,
    and the tool does not run on the approver's late decision."""
    net.servers = {SERVER_B: ["delete_record"]}
    store.sessions.rows[SESSION_ID] = make_session([SERVER_B])
    read_policy = store.tool_policies.get

    async def policy_read_during_a_withdrawal(server, tool_name):
        # /respond awaits this after it saw the request pending.
        store.approvals.rows["appr-1"].status = ApprovalStatus.withdrawn
        return await read_policy(server, tool_name)

    monkeypatch.setattr(store.tool_policies, "get", policy_read_during_a_withdrawal)

    r = api.post("/approvals/appr-1/respond", json={"approved": True, "decided_by": None}, headers=MANAGER)

    assert r.status_code == 409
    assert store.approvals.rows["appr-1"].status == ApprovalStatus.withdrawn
    assert net.calls == []
    assert store.sessions.messages == []
    assert engine.resumed == []


def test_restart_path_runs_on_the_server_the_request_recorded(api, net, store, engine):
    """A request records its tool's server, and the approved call runs there
    even when the session's first server offers a tool of the same name."""
    net.servers = {SERVER_A: ["delete_record"], SERVER_B: ["delete_record"]}
    store.sessions.rows[SESSION_ID] = make_session([SERVER_A, SERVER_B])
    store.approvals.rows["appr-1"].tool_server = SERVER_B

    r = api.post("/approvals/appr-1/respond", json={"approved": True, "decided_by": None}, headers=MANAGER)

    assert r.status_code == 200
    assert [url for url, _ in net.connections] == [f"{SERVER_B}/mcp"]
