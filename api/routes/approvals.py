"""
Escalation approval endpoints.

External systems (Teams bot, Discord bot, email service) call these endpoints
to respond to high-risk tool approvals. The orchestrator does not own
notification delivery — it fires a webhook and waits for a callback here.

Auth: same Bearer token for now. When Keycloak is added, the token's role
claims will be checked against approval_request.approver_role.
"""

import asyncio
import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from typing import Optional

from api.deps import AuthContext, get_store, owns_or_admin, require_auth, get_engine
from core.engine.tools import (
    audit, audit_decision, expired_outcome, rejection_message, run_approved_call, withdrawn_outcome,
)
from core.mcp.client import mcp_client
from core.session import SessionState
from models.messages import ModelMessage, Role

router = APIRouter(prefix="/approvals", tags=["approvals"])


class RespondRequest(BaseModel):
    approved: bool
    decided_by: Optional[str]          # identifier of the approver (user, bot name, etc.)
    patched_args: Optional[dict] = None  # optionally override the tool arguments


@router.get("/pending")
async def list_pending(role: Optional[str] = None, store=Depends(get_store), auth: AuthContext = Depends(require_auth)):
    """Pending approvals the caller may decide: for ?role=<role> (one they
    hold), or without it for every role they hold. Each names who asked,
    since nobody may approve their own request."""
    if role is not None:
        if role not in auth.roles:
            raise HTTPException(status_code=403, detail="User does not have said role")
        roles = [role]
    else:
        roles = list(dict.fromkeys(auth.roles))

    approvals = [a for r in roles for a in await store.approvals.list_pending(r)]
    approvals.sort(key=lambda a: a.created_at)
    return [
        {
            "approval_id": a.id,
            "session_id": a.session_id,
            "tool": a.tool_name,
            "args": a.tool_args,
            "risk": a.risk,
            "approver_role": a.approver_role,
            "requested_by": a.user_id,
            "own_request": a.user_id == auth.user_id,
            "created_at": a.created_at,
            "expires_at": a.expires_at,
        }
        for a in approvals
    ]


@router.get("/{approval_id}")
async def get_approval(approval_id: str, store=Depends(get_store), auth=Depends(require_auth)):
    approval = await store.approvals.get(approval_id)
    if approval is None:
        raise HTTPException(status_code=404, detail="Approval not found.")
    if not (owns_or_admin(approval.user_id, auth) or approval.approver_role in auth.roles):
        raise HTTPException(status_code=403, detail="User is not the approver.")
    return {
        "approval_id": approval.id,
        "session_id": approval.session_id,
        "tool": approval.tool_name,
        "args": approval.tool_args,
        "risk": approval.risk,
        "approver_role": approval.approver_role,
        "status": approval.status,
        "decided_by": approval.decided_by,
        "decided_at": approval.decided_at,
        "created_at": approval.created_at,
        "expires_at": approval.expires_at,
    }


@router.get("/{approval_id}/conversation")
async def get_approval_conversation(approval_id: str, store=Depends(get_store), auth=Depends(require_auth)):
    """The chat that led to a request, so its approver decides knowing why the
    agent asked. An approver (a holder of the request's approver role) may read
    it only while the request is pending: one conversation for one decision,
    not general access to other people's chats. The requester and admins may
    always read it. Only what the requester saw is returned: their messages, the
    agent's answers and the tool calls the agent made, with their arguments and
    results (the chat shows those too), never the system prompt. Every read is
    audited."""
    approval = await store.approvals.get(approval_id)
    if approval is None:
        raise HTTPException(status_code=404, detail="Approval not found.")
    if not owns_or_admin(approval.user_id, auth):
        if approval.approver_role not in auth.roles:
            raise HTTPException(status_code=403, detail="User is not the approver.")
        if approval.status != "pending":
            raise HTTPException(status_code=403, detail=(
                f"Approval already {approval.status}; its conversation was readable "
                "only while it waited."))

    session = await store.sessions.get(approval.session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found.")

    audit.info("approval=%s conversation viewed by=%s", approval.id, auth.user_id)
    return {
        "approval_id": approval.id,
        "session_id": approval.session_id,
        "requested_by": approval.user_id,
        "messages": conversation_items(session.messages),
    }


# A tool result longer than this is cut: the approver needs what the agent
# acted on, not a whole export.
MAX_TOOL_RESULT_CHARS = 4000


def conversation_items(messages: list[ModelMessage]) -> list[dict]:
    """The chat in order, as its requester saw it: user and agent messages,
    and each tool call the agent made with its arguments and its result
    ("result": None for a call with no result yet, such as the one waiting for
    this approval). System messages are left out."""
    results = {m.tool_call_id: m.content for m in messages if m.role == Role.tool and m.tool_call_id}
    items: list[dict] = []
    for m in messages:
        if m.role == Role.user and m.content:
            items.append({"role": "user", "content": m.content})
        elif m.role == Role.assistant:
            if m.content:
                items.append({"role": "assistant", "content": m.content})
            for call in m.tool_calls or []:
                fn = call.get("function") or {}
                raw = fn.get("arguments") or "{}"
                try:
                    args = json.loads(raw) if isinstance(raw, str) else raw
                except ValueError:
                    args = {"_unparsed": raw}
                result = results.get(call.get("id"))
                if result is not None and len(result) > MAX_TOOL_RESULT_CHARS:
                    result = result[:MAX_TOOL_RESULT_CHARS] + "…"
                items.append({
                    "role": "tool",
                    "call_id": call.get("id"),
                    "tool": fn.get("name"),
                    "args": args,
                    "result": result,
                })
    return items


async def _approved_server(approval, session) -> str:
    """The server the request's tool is served from: recorded with the
    request, or for one recorded before that, the session's server that
    offers the tool ("" when none does)."""
    if approval.tool_server:
        return approval.tool_server
    try:
        return await mcp_client.tool_server(approval.tool_name, session.mcp_servers)
    except LookupError:
        return ""


@router.post("/{approval_id}/respond")
async def respond_to_approval(
    approval_id: str,
    body: RespondRequest,
    store=Depends(get_store),
    auth=Depends(require_auth),
    engine=Depends(get_engine),
):
    approval = await store.approvals.get(approval_id)



    if approval is None:
        raise HTTPException(status_code=404, detail="Approval not found.")
    if approval.status != "pending":
        raise HTTPException(status_code=409, detail=f"Approval already {approval.status}.")

    if auth.user_id == approval.user_id:
        raise HTTPException(status_code=403, detail="User cannot approve themselve.")

    if not approval.approver_role in auth.roles:
        raise HTTPException(status_code=403, detail="User is not the approver.")

    session = await store.sessions.get(approval.session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found.")

    record = session.approval_record
    if record is not None and (record.request_id != approval_id or record.risk != "high"):
        raise HTTPException(status_code=409, detail="Approval is not the session's pending escalation.")

    # Only the restart path (no live record) relaunches the loop, so only it
    # must find the session idle. On the normal path the engine is running by
    # design: it is the task suspended on this approval.
    if record is None and session.is_busy():
        raise HTTPException(status_code=409, detail="Session is busy try later.")

    # Past expires_at no decision counts. The request is closed as timed out
    # and the waiting call ends, live or after a restart (T6). The engine's
    # own timeout normally gets here first; this covers a restart in between.
    if approval.expires_at is not None and approval.expires_at <= datetime.now(timezone.utc):
        if await store.approvals.expire(approval_id):
            outcome = expired_outcome()
            audit_decision(approval, outcome["decision"], outcome["decided_by"],
                           f"{auth.user_id} answered after expiry")
            if record is not None:
                session.approval_set_result(outcome)
            else:
                await _resume_with(session, approval, rejection_message(approval.tool_name, outcome), store, engine)
        raise HTTPException(status_code=409, detail="Approval expired before it was decided.")

    # The administrator may have changed or removed the tool's approver while
    # the request waited. A decision under the old configuration can then only
    # close the request: it is recorded as rejected and the tool does not run.
    current = await store.tool_policies.get(await _approved_server(approval, session), approval.tool_name)
    approver_changed = current is None or current.approver_role != approval.approver_role
    approved = body.approved and not approver_changed

    decided_by=auth.user_id
    if not await store.approvals.resolve(
        approval_id=approval_id,
        approved=approved,
        decided_by=decided_by,
        patched_args=body.patched_args,
    ):
        current = await store.approvals.get(approval_id)
        status = current.status if current is not None else "closed"
        raise HTTPException(status_code=409, detail=f"Approval already {status}.")

    outcome = {
        "decision": "approved" if approved else "rejected",
        "decided_by": decided_by,
        "patched_args": body.patched_args,
    }
    if approver_changed:
        outcome["reason"] = "the tool's approver was changed by an administrator while the request waited."
    audit_decision(approval, outcome["decision"], decided_by, outcome.get("reason", ""))

    if record is not None:
        # Normal path: server is still running, engine is suspended on the future
        session.approval_set_result(outcome)
    else:
        # Restart path: server restarted, no live future.
        # Inject the tool result directly into history and relaunch the loop.
        if approved:
            # The same path as a live approval (re-check, R6). It runs for the
            # ORIGINAL requester, not the approver: after a restart that
            # identity comes from the persisted approval record (§3.9), and
            # the tool is found on the session's own servers.
            tool_result, _ = await run_approved_call(
                approval.tool_name, approval.tool_args, body.patched_args, session.mcp_servers,
                user_id=approval.user_id, roles=approval.roles, store=store, edited_by="Approver",
                server=approval.tool_server,
            )
        else:
            tool_result = rejection_message(approval.tool_name, outcome)
        await _resume_with(session, approval, tool_result, store, engine)

    if approver_changed and body.approved:
        return JSONResponse(status_code=409, content={"detail": (
            "Not approved: the tool's approver was changed while the request waited, "
            "so the request was closed as rejected.")})
    return {"status": "ok", "decision": outcome["decision"]}


@router.post("/{approval_id}/withdraw")
async def withdraw_approval(
    approval_id: str,
    store=Depends(get_store),
    auth=Depends(require_auth),
    engine=Depends(get_engine),
):
    """The requester takes back their own pending high-risk request. The call
    does not run and the agent is told it was withdrawn. Only the person who
    asked may do this; deciding stays with the approvers (/respond), so this
    never lets a requester decide their own request in the other direction.
    It is what ends a request that would otherwise wait for an approver who
    never comes, which matters most for a tool whose requests never expire."""
    approval = await store.approvals.get(approval_id)
    if approval is None:
        raise HTTPException(status_code=404, detail="Approval not found.")
    if approval.user_id is None or auth.user_id != approval.user_id:
        raise HTTPException(status_code=403, detail="Only the person who asked can withdraw the request.")
    if approval.status != "pending":
        raise HTTPException(status_code=409, detail=f"Approval already {approval.status}.")

    session = await store.sessions.get(approval.session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found.")
    record = session.approval_record
    if record is not None and (record.request_id != approval_id or record.risk != "high"):
        raise HTTPException(status_code=409, detail="Approval is not the session's pending escalation.")
    if record is None and session.is_busy():
        raise HTTPException(status_code=409, detail="Session is busy try later.")

    # The same row an approver's decision or the expiry would close: whoever
    # gets there first wins, and the others see 409.
    if not await store.approvals.withdraw(approval_id, auth.user_id):
        current = await store.approvals.get(approval_id)
        status = current.status if current is not None else "closed"
        raise HTTPException(status_code=409, detail=f"Approval already {status}.")

    outcome = withdrawn_outcome(auth.user_id)
    audit_decision(approval, outcome["decision"], auth.user_id, outcome["reason"])
    if record is not None:
        session.approval_set_result(outcome)
    else:
        await _resume_with(session, approval, rejection_message(approval.tool_name, outcome), store, engine)
    return {"status": "ok", "decision": outcome["decision"]}


async def _resume_with(session, approval, tool_result: str, store, engine) -> None:
    """Restart path: no engine task waits on this approval, so the tool result
    goes straight into the history and the loop is relaunched."""
    msg = ModelMessage(role=Role.tool, content=tool_result, tool_call_id=approval.call_id)
    session.messages.append(msg)
    await store.sessions.add_message(session.session_id, msg)
    session.set_state(SessionState.active)
    session.agent_task = asyncio.create_task(engine.resume(session, store))
