"""Approval routing tests — each endpoint may only resolve the approval it owns.

Spec under test:
  - POST /chat/{sid}/confirm resolves a pending medium-risk approval
  - POST /chat/{sid}/confirm cannot resolve a high-risk escalation → 400, engine keeps waiting
  - POST /approvals/{id}/respond resolves the pending high-risk approval with the same id
  - POST /approvals/{id}/respond with an id that is not the session's pending one → 409,
    engine keeps waiting, and the decision is not persisted
  - POST /approvals/{id}/respond cannot resolve a pending medium-risk approval → 409

The engine is not run: the test puts a pending approval record on the session directly
and checks whether the routes resolve its future.

Run from the repo root:
    uv run --with pytest python -m pytest tests -v
"""

import os
from datetime import datetime, timezone

os.environ.setdefault("LLM_API_KEY", "test")

import asyncio

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from config import get_settings
import api.deps as deps
from api.routes import approvals as approvals_routes
from api.routes import chat as chat_routes
from core.session import ApprovalRecord as PendingApproval
from core.session import Session
from models.approvals import ApprovalRecord, ApprovalStatus
from models.tool_policy import ToolPolicyRecord

USER = {"Authorization": "Bearer user-token"}
MANAGER = {"Authorization": "Bearer manager-token"}

_TOKENS = {
    "user-token": ({"sub": "user-1"}, ["user"]),
    "manager-token": ({"sub": "manager-1"}, ["manager"]),
}

SESSION_ID = "session-1"


class FakeSessions:
    def __init__(self):
        self.rows: dict[str, Session] = {}

    async def get(self, session_id):
        return self.rows.get(session_id)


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
        # The administrator's policy store: delete_record is approved by a manager.
        self.rows = {"delete_record": ToolPolicyRecord(
            tool_name="delete_record", allowed_roles=["user"], approver_role="manager")}

    async def get(self, server, tool_name):
        return self.rows.get(tool_name)


class FakeStore:
    """In-memory stand-in for the session + approval half of the Store."""

    def __init__(self):
        self.sessions = FakeSessions()
        self.approvals = FakeApprovals()
        self.tool_policies = FakeToolPolicies()

    def add_approval(self, approval_id, session_id=SESSION_ID):
        self.approvals.rows[approval_id] = ApprovalRecord(
            id=approval_id, session_id=session_id, call_id=f"call-{approval_id}",
            tool_name="delete_record", tool_args={"record_id": "1"}, risk="high",
            approver_role="manager", status=ApprovalStatus.pending,
            created_at=datetime.now(timezone.utc), user_id="user-1", roles=["user"],
        )


@pytest.fixture
def loop():
    # Futures only need a loop to be created on; resolving one with no awaiters
    # doesn't require the loop to run.
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest.fixture
def store():
    return FakeStore()


@pytest.fixture
def session(store):
    session = Session(SESSION_ID)
    session.user_id = "user-1"
    session.roles = ["user"]
    store.sessions.rows[SESSION_ID] = session
    return session


@pytest.fixture
def client(store, monkeypatch):
    monkeypatch.setattr(get_settings(), "AUTH_DISABLED", False)

    async def fake_verify_token(token):
        return _TOKENS[token][0]

    async def fake_get_roles(claims, token):
        return _TOKENS[token][1]

    monkeypatch.setattr(deps, "verify_token", fake_verify_token)
    monkeypatch.setattr(deps, "get_roles", fake_get_roles)

    app = FastAPI()
    app.include_router(chat_routes.router)
    app.include_router(approvals_routes.router)
    app.state.store = store
    return TestClient(app)


def pend(session, loop, request_id, risk):
    """Simulate the engine suspended on an approval."""
    future = loop.create_future()
    session.approval_record = PendingApproval(request_id=request_id, risk=risk, future=future)
    return future


# ── /chat/{sid}/confirm ──────────────────────────────────────────────────────

def test_confirm_resolves_medium_risk(client, session, loop):
    future = pend(session, loop, "req-medium", "medium")

    r = client.post(f"/chat/{SESSION_ID}/confirm", json={"approved": True, "args": {}}, headers=USER)

    assert r.status_code == 200
    assert future.done()
    assert future.result()["approved"] is True


def test_confirm_cannot_resolve_high_risk(client, session, store, loop):
    """The original bug: the session owner self-approved a manager escalation."""
    store.add_approval("appr-1")
    future = pend(session, loop, "appr-1", "high")

    r = client.post(f"/chat/{SESSION_ID}/confirm", json={"approved": True, "args": {}}, headers=USER)

    assert r.status_code == 400
    assert not future.done()
    assert store.approvals.rows["appr-1"].status == ApprovalStatus.pending


# ── /approvals/{id}/respond ──────────────────────────────────────────────────

def test_respond_resolves_matching_high_risk(client, session, store, loop):
    store.add_approval("appr-1")
    future = pend(session, loop, "appr-1", "high")

    r = client.post("/approvals/appr-1/respond", json={"approved": True, "decided_by": None}, headers=MANAGER)

    assert r.status_code == 200
    assert future.done()
    assert future.result()["decision"] == "approved"
    assert future.result()["decided_by"] == "manager-1"


def test_respond_with_stale_id_does_not_resolve_current(client, session, store, loop):
    """A leftover pending row from an earlier escalation must not answer the live one."""
    store.add_approval("appr-old")
    store.add_approval("appr-new")
    future = pend(session, loop, "appr-new", "high")

    r = client.post("/approvals/appr-old/respond", json={"approved": True, "decided_by": None}, headers=MANAGER)

    assert r.status_code == 409
    assert not future.done()
    assert store.approvals.resolved == []
    assert session.agent_task is None  # restart path must not relaunch the loop


def test_respond_cannot_resolve_medium_risk(client, session, store, loop):
    store.add_approval("appr-1")
    future = pend(session, loop, "req-medium", "medium")

    r = client.post("/approvals/appr-1/respond", json={"approved": True, "decided_by": None}, headers=MANAGER)

    assert r.status_code == 409
    assert not future.done()
    assert store.approvals.resolved == []
