"""Approval flow tests — the engine really suspends on an approval and resumes on the decision.

Unlike test_approval_routing.py, which puts a pending record on the session by hand,
these tests run the real handle_tool → _confirm_with_user / _escalate path and resolve
it through the real route handlers, called directly so they share the engine's event loop.

Spec under test:
  - medium risk: the engine waits for POST /chat/{sid}/confirm; approve runs the tool
    once with the original args, as the session's user
  - medium risk: reject never runs the tool and is not a failure
  - medium risk: edited args are what the tool runs with
  - medium risk: a leftover approval record from an earlier call does not answer this one
  - high risk: the engine waits for POST /approvals/{id}/respond while its own task is
    running (the live path must not answer "session busy"); approve runs the tool
  - high risk: a reject by the approver never runs the tool
  - an approved call is checked again when it runs (R6): permission removed while it
    waited → it does not run (medium and high risk)
  - high risk: an approver changed by the administrator while the call waited closes the
    request as rejected (409), the tool does not run
  - high risk: the approver role comes from the administrator's policy store, not from
    the tool server; with none configured the call is denied and no approval is created
  - high risk: each tool's policy sets how long its requests wait; 0 = never expire
  - high risk: the requester can withdraw their own pending request, nobody else can,
    and a withdrawn call never runs
  - after any decision the session is active again with no pending approval

Run from the repo root:
    uv run --with pytest python -m pytest tests -v
"""

import os
from datetime import datetime, timedelta, timezone

os.environ.setdefault("LLM_API_KEY", "test")

import asyncio
import json
import uuid

import pytest

from api.deps import AuthContext
from api.routes import approvals as approvals_routes
from api.routes import chat as chat_routes
from core.engine import tools
from core.session import ApprovalRecord as PendingApproval
from core.session import Session, SessionState
from models.approvals import ApprovalRecord, ApprovalStatus
from models.tool_policy import ToolPolicyRecord

SESSION_ID = "session-1"
MCP_URLS = ["http://tools"]
MANAGER = AuthContext(user_id="manager-1", roles=["manager"])


class FakeSessions:
    def __init__(self):
        self.rows: dict[str, Session] = {}
        self.messages: list = []

    async def get(self, session_id):
        return self.rows.get(session_id)

    async def add_message(self, session_id, msg):
        self.messages.append(msg)


class FakeApprovals:
    def __init__(self):
        self.rows: dict[str, ApprovalRecord] = {}
        self.timeout = 3600.0   # seconds until a new approval expires

    async def create(self, *, session_id, call_id, tool_name, tool_args, risk,
                     approver_role, tool_metadata, user_id, roles, timeout_seconds=None,
                     tool_server=""):
        # The tool's own timeout from its policy; None = the default, 0 = never.
        timeout = self.timeout if timeout_seconds is None else timeout_seconds
        approval = ApprovalRecord(
            id=str(uuid.uuid4()), session_id=session_id, call_id=call_id,
            tool_name=tool_name, tool_args=tool_args, risk=risk,
            approver_role=approver_role, status=ApprovalStatus.pending,
            created_at=datetime.now(timezone.utc), user_id=user_id, roles=roles,
            tool_metadata=tool_metadata, tool_server=tool_server,
            expires_at=datetime.now(timezone.utc) + timedelta(seconds=timeout) if timeout else None,
        )
        self.rows[approval.id] = approval
        return approval

    async def get(self, approval_id):
        return self.rows.get(approval_id)

    async def resolve(self, approval_id, approved, decided_by, patched_args=None):
        approval = self.rows[approval_id]
        if approval.status != ApprovalStatus.pending:
            return False
        approval.status = ApprovalStatus.approved if approved else ApprovalStatus.rejected
        approval.decided_by = decided_by
        approval.patched_args = patched_args
        return True

    async def expire(self, approval_id):
        approval = self.rows[approval_id]
        if approval.status != ApprovalStatus.pending:
            return False
        approval.status = ApprovalStatus.time_out
        return True

    async def withdraw(self, approval_id, withdrawn_by):
        approval = self.rows[approval_id]
        if approval.status != ApprovalStatus.pending:
            return False
        approval.status = ApprovalStatus.withdrawn
        approval.decided_by = withdrawn_by
        return True


class FakeToolPolicies:
    def __init__(self):
        # The administrator's policy store: the approver of each high-risk tool.
        self.rows: dict[str, ToolPolicyRecord] = {
            "mark_invoice_paid": ToolPolicyRecord(
                tool_name="mark_invoice_paid", allowed_roles=["user"], approver_role="manager"),
        }

    async def get(self, server, tool_name):
        # Every tool here is served by MCP_URLS[0].
        return self.rows.get(tool_name) if server == MCP_URLS[0] else None


class FakeStore:
    """In-memory stand-in for what handle_tool and the approval routes use."""

    def __init__(self):
        self.sessions = FakeSessions()
        self.approvals = FakeApprovals()
        self.tool_policies = FakeToolPolicies()


class FakeTools:
    """The MCP side: every tool is allowed and records how it was called."""

    def __init__(self):
        self.calls: list[dict] = []
        self.allowed = True   # what the role check answers; a test flips it while a call waits

    async def is_tool_allowed(self, server, tool_name, roles, store):
        return self.allowed

    def declared_policy(self, server, tool_name):
        return {"risk": "high", "approver_role": "manager", "restricted": False}

    async def tool_server(self, name, mcp_urls):
        return MCP_URLS[0]

    async def call_tool(self, name, args, mcp_urls=None, user_id=None, roles=None, server=None):
        self.calls.append({"name": name, "args": args, "mcp_urls": mcp_urls,
                           "user_id": user_id, "roles": roles, "server": server})
        return f"ok:{name}"


@pytest.fixture
def store():
    return FakeStore()


@pytest.fixture
def mcp(monkeypatch):
    fake = FakeTools()
    for name in ("is_tool_allowed", "declared_policy", "tool_server", "call_tool"):
        monkeypatch.setattr(tools.mcp_client, name, getattr(fake, name))
    return fake


@pytest.fixture
def session(store):
    session = Session(SESSION_ID)
    session.user_id = "user-1"
    session.roles = ["user"]
    session.mcp_servers = list(MCP_URLS)
    store.sessions.rows[SESSION_ID] = session
    return session


def tool_call(name="mark_invoice_paid", args=None):
    return {"id": "call-1", "name": name, "arguments": json.dumps(args or {"number": "2026-0103"})}


async def start(session, store, risk, call=None):
    """Run handle_tool as the engine would (as the session's task) and wait until it
    is suspended on the approval."""
    call = call or tool_call()
    task = asyncio.create_task(
        tools.handle_tool(session, call, {call["name"]: risk}, store, session.mcp_servers))
    session.agent_task = task
    waiting = {"medium": SessionState.awaiting_user_confirmation,
               "high": SessionState.awaiting_escalation_approval}[risk]
    for _ in range(100):
        if session.state == waiting or task.done():
            break
        await asyncio.sleep(0)
    assert not task.done(), f"engine did not wait for the approval: {store.sessions.messages[-1].content if store.sessions.messages else task.result()}"
    assert session.state == waiting
    return task


def last_tool_result(store) -> str:
    return store.sessions.messages[-1].content


def assert_settled(session):
    assert session.approval_record is None
    assert session.pending_tool_call is None
    assert session.state == SessionState.active


# ── medium risk: POST /chat/{sid}/confirm ────────────────────────────────────

def test_medium_risk_waits_for_confirm_and_runs_on_approve(session, store, mcp):
    async def scenario():
        task = await start(session, store, "medium")
        assert mcp.calls == []
        assert session.approval_record is not None and session.approval_record.risk == "medium"

        await chat_routes.post_confirm(chat_routes.ConfirmRequest(approved=True), session, REQUESTER)
        return await task

    is_error = asyncio.run(scenario())

    assert is_error is False
    assert mcp.calls == [{"name": "mark_invoice_paid", "args": {"number": "2026-0103"},
                          "mcp_urls": MCP_URLS, "user_id": "user-1", "roles": ["user"],
                          "server": MCP_URLS[0]}]
    assert last_tool_result(store) == "ok:mark_invoice_paid"
    assert_settled(session)


def test_medium_risk_decision_is_audited_with_who_decided(session, store, mcp, caplog):
    async def scenario():
        task = await start(session, store, "medium")
        await chat_routes.post_confirm(chat_routes.ConfirmRequest(approved=False), session, REQUESTER)
        return await task

    with caplog.at_level("INFO", logger="audit.approval"):
        asyncio.run(scenario())

    lines = [r.getMessage() for r in caplog.records if r.name == "audit.approval"]
    assert len(lines) == 1
    assert "tool=mark_invoice_paid" in lines[0]
    assert f"session={session.session_id}" in lines[0]
    assert "requester=user-1 decision=rejected by=user-1" in lines[0]


def test_cancel_answers_a_pending_medium_confirmation_with_a_rejection(session, store, mcp, caplog):
    async def scenario():
        task = await start(session, store, "medium")
        await chat_routes.cancel_session(session, REQUESTER)
        return await task

    with caplog.at_level("INFO", logger="audit.approval"):
        is_error = asyncio.run(scenario())

    assert is_error is False
    assert mcp.calls == []
    assert "rejected" in last_tool_result(store)
    assert session.cancel_requested is True  # the loop stops the turn after this call
    assert_settled(session)
    (line,) = [r.getMessage() for r in caplog.records if r.name == "audit.approval"]
    assert "decision=rejected by=user-1" in line


def test_cancel_leaves_a_pending_high_risk_request_waiting(session, store, mcp):
    async def scenario():
        task = await start(session, store, "high")
        await chat_routes.cancel_session(session, REQUESTER)
        for _ in range(20):
            await asyncio.sleep(0)
        still_waiting = not task.done()
        task.cancel()
        return still_waiting

    assert asyncio.run(scenario()) is True
    (approval,) = store.approvals.rows.values()
    assert approval.status == ApprovalStatus.pending
    assert mcp.calls == []


def test_text_streamed_before_a_tool_call_is_stored_with_the_call(session, store, mcp):
    call = tool_call()
    asyncio.run(tools.handle_tool(session, call, {call["name"]: "low"}, store, session.mcp_servers,
                                  content="Marking it paid."))

    assistant = store.sessions.messages[0]
    assert assistant.content == "Marking it paid."
    assert assistant.tool_calls[0]["id"] == "call-1"


def test_medium_risk_reject_does_not_run_the_tool(session, store, mcp):
    async def scenario():
        task = await start(session, store, "medium")
        await chat_routes.post_confirm(chat_routes.ConfirmRequest(approved=False), session, REQUESTER)
        return await task

    is_error = asyncio.run(scenario())

    assert is_error is False  # a rejection is not a tool failure
    assert mcp.calls == []
    assert "rejected" in last_tool_result(store)
    assert_settled(session)


def test_medium_risk_runs_with_the_edited_args(session, store, mcp):
    async def scenario():
        task = await start(session, store, "medium")
        edited = {"number": "2026-0103", "paid_on": "2026-11-18"}
        await chat_routes.post_confirm(chat_routes.ConfirmRequest(approved=True, args=edited), session, REQUESTER)
        return await task

    asyncio.run(scenario())

    assert mcp.calls[0]["args"] == {"number": "2026-0103", "paid_on": "2026-11-18"}
    assert "User edited args" in last_tool_result(store)


def test_medium_risk_does_not_reuse_a_leftover_record(session, store, mcp):
    """A record left from an earlier call (already resolved) must not stand in for this one."""
    async def scenario():
        stale = asyncio.get_running_loop().create_future()
        stale.set_result({"approved": True, "args": None})
        session.approval_record = PendingApproval(request_id="old", risk="medium", future=stale)

        task = await start(session, store, "medium")
        assert mcp.calls == []  # still waiting: the stale approval did not run it
        assert session.approval_record.request_id != "old"

        await chat_routes.post_confirm(chat_routes.ConfirmRequest(approved=True), session, REQUESTER)
        return await task

    asyncio.run(scenario())

    assert len(mcp.calls) == 1
    assert_settled(session)


# ── high risk: POST /approvals/{id}/respond ──────────────────────────────────

def respond(store, approval_id, approved):
    return approvals_routes.respond_to_approval(
        approval_id,
        approvals_routes.RespondRequest(approved=approved, decided_by=None),
        store=store, auth=MANAGER, engine=None,
    )


def test_high_risk_waits_for_the_approver_and_runs_on_approve(session, store, mcp):
    async def scenario():
        task = await start(session, store, "high")
        assert mcp.calls == []
        (approval_id,) = store.approvals.rows
        assert session.approval_record.request_id == approval_id

        # The engine's own task is running (it is suspended here): the live path
        # must resolve it, not refuse with "session busy".
        assert session.is_busy()
        r = await respond(store, approval_id, approved=True)
        assert r["decision"] == "approved"
        return await task, approval_id

    is_error, approval_id = asyncio.run(scenario())

    assert is_error is False
    assert mcp.calls == [{"name": "mark_invoice_paid", "args": {"number": "2026-0103"},
                          "mcp_urls": MCP_URLS, "user_id": "user-1", "roles": ["user"],
                          "server": MCP_URLS[0]}]
    assert store.approvals.rows[approval_id].status == ApprovalStatus.approved
    assert store.approvals.rows[approval_id].decided_by == "manager-1"
    assert session.pending_approval_id is None
    assert_settled(session)


def test_high_risk_reject_does_not_run_the_tool(session, store, mcp):
    async def scenario():
        task = await start(session, store, "high")
        (approval_id,) = store.approvals.rows
        await respond(store, approval_id, approved=False)
        return await task

    is_error = asyncio.run(scenario())

    assert is_error is False
    assert mcp.calls == []
    assert "rejected by manager-1" in last_tool_result(store)
    assert_settled(session)


def test_high_risk_cannot_be_confirmed_by_the_session_user(session, store, mcp):
    """The medium-risk confirm route must still refuse a live escalation."""
    async def scenario():
        task = await start(session, store, "high")
        with pytest.raises(Exception) as exc:
            await chat_routes.post_confirm(chat_routes.ConfirmRequest(approved=True), session, REQUESTER)
        assert getattr(exc.value, "status_code", None) == 400
        assert mcp.calls == []
        assert not task.done()
        task.cancel()

    asyncio.run(scenario())


def test_high_risk_approver_comes_from_the_policy_store(session, store, mcp):
    """The tool server declares approver_role "manager"; the administrator set "finance"."""
    store.tool_policies.rows["mark_invoice_paid"].approver_role = "finance"

    async def scenario():
        task = await start(session, store, "high")
        (approval,) = store.approvals.rows.values()
        assert approval.approver_role == "finance"
        assert approval.tool_metadata["approver_role"] == "finance"

        with pytest.raises(Exception) as exc:      # the server's "manager" cannot decide
            await respond(store, approval.id, approved=True)
        assert getattr(exc.value, "status_code", None) == 403
        assert mcp.calls == []
        task.cancel()

    asyncio.run(scenario())


def test_high_risk_without_an_approver_in_the_store_is_denied(session, store, mcp):
    """Even though the tool server declares one: only the administrator names approvers."""
    del store.tool_policies.rows["mark_invoice_paid"]

    async def scenario():
        call = tool_call()
        return await tools.handle_tool(session, call, {call["name"]: "high"}, store, session.mcp_servers)

    is_error = asyncio.run(scenario())

    assert is_error is True
    assert store.approvals.rows == {}
    assert mcp.calls == []
    assert "no" in last_tool_result(store).lower() and "approver" in last_tool_result(store)
    assert_settled(session)


def test_medium_risk_rechecks_permission_when_the_call_runs(session, store, mcp):
    async def scenario():
        task = await start(session, store, "medium")
        mcp.allowed = False   # the administrator removed the user's access meanwhile
        await chat_routes.post_confirm(chat_routes.ConfirmRequest(approved=True), session, REQUESTER)
        return await task

    is_error = asyncio.run(scenario())

    assert is_error is True
    assert mcp.calls == []
    assert "no longer allowed" in last_tool_result(store)
    assert_settled(session)


def test_high_risk_rechecks_permission_when_the_call_runs(session, store, mcp):
    async def scenario():
        task = await start(session, store, "high")
        (approval_id,) = store.approvals.rows
        mcp.allowed = False
        await respond(store, approval_id, approved=True)
        return await task

    is_error = asyncio.run(scenario())

    assert is_error is True
    assert mcp.calls == []
    assert "no longer allowed" in last_tool_result(store)
    assert_settled(session)


def test_high_risk_approver_changed_while_waiting_closes_the_request(session, store, mcp):
    async def scenario():
        task = await start(session, store, "high")
        (approval_id,) = store.approvals.rows
        store.tool_policies.rows["mark_invoice_paid"].approver_role = "finance"

        r = await respond(store, approval_id, approved=True)
        assert r.status_code == 409
        return await task, approval_id

    is_error, approval_id = asyncio.run(scenario())

    assert is_error is False          # closed as rejected, not a tool failure
    assert mcp.calls == []
    assert store.approvals.rows[approval_id].status == ApprovalStatus.rejected
    assert "did not run" in last_tool_result(store)
    assert_settled(session)


def test_high_risk_edited_args_are_reported_to_the_model(session, store, mcp):
    async def scenario():
        task = await start(session, store, "high")
        (approval_id,) = store.approvals.rows
        await approvals_routes.respond_to_approval(
            approval_id,
            approvals_routes.RespondRequest(approved=True, decided_by=None,
                                            patched_args={"number": "2026-0104"}),
            store=store, auth=MANAGER, engine=None,
        )
        return await task

    asyncio.run(scenario())

    assert mcp.calls[0]["args"] == {"number": "2026-0104"}
    assert "Approver edited args" in last_tool_result(store)


# ── expiry: nobody deciding must not hold the session forever (T6) ───────────

def test_high_risk_times_out_when_nobody_decides(session, store, mcp):
    store.approvals.timeout = 0.05

    async def scenario():
        task = await start(session, store, "high")
        return await asyncio.wait_for(task, 2)

    is_error = asyncio.run(scenario())

    (approval,) = store.approvals.rows.values()
    assert is_error is False
    assert mcp.calls == []
    assert approval.status == ApprovalStatus.time_out
    assert "expired" in last_tool_result(store)
    assert_settled(session)


def test_respond_after_expiry_is_refused_and_ends_the_wait(session, store, mcp):
    async def scenario():
        task = await start(session, store, "high")
        (approval,) = store.approvals.rows.values()
        # Expired while the server was busy elsewhere: the engine's own timer
        # has not fired yet, the approver's late answer arrives first.
        approval.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        with pytest.raises(Exception) as exc:
            await respond(store, approval.id, approved=True)
        assert getattr(exc.value, "status_code", None) == 409
        return await asyncio.wait_for(task, 2), approval

    is_error, approval = asyncio.run(scenario())

    assert is_error is False
    assert mcp.calls == []
    assert approval.status == ApprovalStatus.time_out
    assert "expired" in last_tool_result(store)
    assert_settled(session)


# ── per-tool expiry and withdrawal ───────────────────────────────────────────

REQUESTER = AuthContext(user_id="user-1", roles=["user"])


def withdraw(store, approval_id, auth=REQUESTER):
    return approvals_routes.withdraw_approval(approval_id, store=store, auth=auth, engine=None)


def test_the_tools_policy_sets_how_long_its_request_waits(session, store, mcp):
    store.tool_policies.rows["mark_invoice_paid"].approval_timeout = 0.05

    async def scenario():
        task = await start(session, store, "high")
        return await asyncio.wait_for(task, 2)

    asyncio.run(scenario())

    (approval,) = store.approvals.rows.values()
    assert approval.status == ApprovalStatus.time_out
    assert mcp.calls == []


def test_a_tool_whose_requests_never_expire_has_no_expiry(session, store, mcp):
    store.tool_policies.rows["mark_invoice_paid"].approval_timeout = 0

    async def scenario():
        task = await start(session, store, "high")
        (approval,) = store.approvals.rows.values()
        assert approval.expires_at is None
        # Still waiting a moment later: nothing times it out.
        await asyncio.sleep(0.05)
        assert not task.done()
        await respond(store, approval.id, approved=True)
        return await task

    asyncio.run(scenario())
    assert len(mcp.calls) == 1


def test_the_requester_can_withdraw_and_the_tool_does_not_run(session, store, mcp):
    async def scenario():
        task = await start(session, store, "high")
        (approval_id,) = store.approvals.rows
        r = await withdraw(store, approval_id)
        assert r["decision"] == "withdrawn"
        return await asyncio.wait_for(task, 2), approval_id

    is_error, approval_id = asyncio.run(scenario())

    assert is_error is False
    assert mcp.calls == []
    assert store.approvals.rows[approval_id].status == ApprovalStatus.withdrawn
    assert store.approvals.rows[approval_id].decided_by == "user-1"
    assert "withdrew" in last_tool_result(store)
    assert_settled(session)


def test_only_the_requester_can_withdraw(session, store, mcp):
    async def scenario():
        task = await start(session, store, "high")
        (approval_id,) = store.approvals.rows
        # Not even the approver: deciding is what /respond is for.
        for someone_else in (MANAGER, AuthContext(user_id="user-2", roles=["user"])):
            with pytest.raises(Exception) as exc:
                await withdraw(store, approval_id, auth=someone_else)
            assert getattr(exc.value, "status_code", None) == 403
        assert store.approvals.rows[approval_id].status == ApprovalStatus.pending
        await respond(store, approval_id, approved=False)
        return await task

    asyncio.run(scenario())
    assert mcp.calls == []


def test_a_decided_request_cannot_be_withdrawn(session, store, mcp):
    async def scenario():
        task = await start(session, store, "high")
        (approval_id,) = store.approvals.rows
        await respond(store, approval_id, approved=True)
        await task
        with pytest.raises(Exception) as exc:
            await withdraw(store, approval_id)
        assert getattr(exc.value, "status_code", None) == 409
        return approval_id

    approval_id = asyncio.run(scenario())
    assert store.approvals.rows[approval_id].status == ApprovalStatus.approved
    assert len(mcp.calls) == 1


# ── the approver reads the conversation behind a request ─────────────────────

def conversation(store, approval_id, auth=MANAGER):
    return approvals_routes.get_approval_conversation(approval_id, store=store, auth=auth)


def chat_so_far(session):
    from models.messages import ModelMessage, Role
    session.messages = [
        ModelMessage(role=Role.system, content="secret system prompt"),
        ModelMessage(role=Role.user, content="mark invoice 2026-0103 paid"),
        ModelMessage(role=Role.assistant, content=None, tool_calls=[{
            "id": "call-0", "type": "function",
            "function": {"name": "lookup_invoice", "arguments": '{"number": "2026-0103"}'}}]),
        ModelMessage(role=Role.tool, content="invoice 2026-0103: 1200 EUR, unpaid", tool_call_id="call-0"),
        ModelMessage(role=Role.assistant, content="I need a manager to approve this."),
    ]


def test_the_approver_reads_what_the_requester_saw_while_the_request_waits(session, store, mcp):
    chat_so_far(session)

    async def scenario():
        task = await start(session, store, "high")
        (approval_id,) = store.approvals.rows
        body = await conversation(store, approval_id)
        await respond(store, approval_id, approved=False)
        await task
        return body

    body = asyncio.run(scenario())
    assert body["requested_by"] == "user-1"
    items = body["messages"]
    # No system prompt; the tool calls come with their arguments and results.
    assert [m["role"] for m in items] == ["user", "tool", "assistant", "tool"]
    assert items[0]["content"] == "mark invoice 2026-0103 paid"
    assert items[1] == {"role": "tool", "call_id": "call-0", "tool": "lookup_invoice",
                        "args": {"number": "2026-0103"}, "result": "invoice 2026-0103: 1200 EUR, unpaid"}
    assert items[2]["content"] == "I need a manager to approve this."
    # The call waiting for this approval: its arguments, no result yet.
    assert items[3]["tool"] == "mark_invoice_paid" and items[3]["result"] is None
    assert all("secret system prompt" not in json.dumps(m) for m in items)


def test_only_the_requests_approver_reads_its_conversation(session, store, mcp):
    async def scenario():
        task = await start(session, store, "high")
        (approval_id,) = store.approvals.rows
        with pytest.raises(Exception) as exc:
            await conversation(store, approval_id, auth=AuthContext(user_id="user-2", roles=["user"]))
        assert getattr(exc.value, "status_code", None) == 403
        await respond(store, approval_id, approved=False)
        return await task

    asyncio.run(scenario())


def test_after_the_decision_the_approver_no_longer_reads_it_but_the_requester_does(session, store, mcp):
    async def scenario():
        task = await start(session, store, "high")
        (approval_id,) = store.approvals.rows
        await respond(store, approval_id, approved=False)
        await task
        with pytest.raises(Exception) as exc:
            await conversation(store, approval_id)
        assert getattr(exc.value, "status_code", None) == 403
        return await conversation(store, approval_id, auth=REQUESTER)

    body = asyncio.run(scenario())
    assert body["session_id"] == SESSION_ID


def test_a_long_tool_result_is_cut_for_the_approver():
    from models.messages import ModelMessage, Role
    long = "x" * (approvals_routes.MAX_TOOL_RESULT_CHARS + 50)
    items = approvals_routes.conversation_items([
        ModelMessage(role=Role.assistant, tool_calls=[{"id": "c", "function": {"name": "export", "arguments": "{}"}}]),
        ModelMessage(role=Role.tool, content=long, tool_call_id="c"),
    ])
    assert len(items[0]["result"]) == approvals_routes.MAX_TOOL_RESULT_CHARS + 1
