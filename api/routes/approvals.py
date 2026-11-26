"""
Escalation approval endpoints.

External systems (Teams bot, Discord bot, email service) call these endpoints
to respond to high-risk tool approvals. The orchestrator does not own
notification delivery — it fires a webhook and waits for a callback here.

Auth: same Bearer token for now. When Keycloak is added, the token's role
claims will be checked against approval_request.approver_role.
"""

import asyncio

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from typing import Optional

from api.deps import AuthContext, get_store, owns_or_admin, require_auth, get_engine
from core.session import SessionState
from models.messages import ModelMessage, Role

router = APIRouter(prefix="/approvals", tags=["approvals"])


class RespondRequest(BaseModel):
    approved: bool
    decided_by: Optional[str]          # identifier of the approver (user, bot name, etc.)
    patched_args: Optional[dict] = None  # optionally override the tool arguments


@router.get("/pending")
async def list_pending(role: str = "manager", store=Depends(get_store), auth: AuthContext = Depends(require_auth)):
    """List pending approvals for a given role. Pass ?role=manager (default)."""
    if not role in auth.roles:
        raise HTTPException(status_code=403, detail="User does not have said role")

    approvals = await store.list_pending_approvals(role)
    return [
        {
            "approval_id": a.id,
            "session_id": a.session_id,
            "tool": a.tool_name,
            "args": a.tool_args,
            "risk": a.risk,
            "approver_role": a.approver_role,
            "created_at": a.created_at,
            "expires_at": a.expires_at,
        }
        for a in approvals
    ]


@router.get("/{approval_id}")
async def get_approval(approval_id: str, store=Depends(get_store), auth=Depends(require_auth)):
    approval = await store.get_approval(approval_id)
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
        "created_at": approval.created_at,
        "expires_at": approval.expires_at,
    }


@router.post("/{approval_id}/respond")
async def respond_to_approval(
    approval_id: str,
    body: RespondRequest,
    store=Depends(get_store),
    auth=Depends(require_auth),
    engine=Depends(get_engine),
):
    approval = await store.get_approval(approval_id)



    if approval is None:
        raise HTTPException(status_code=404, detail="Approval not found.")
    if approval.status != "pending":
        raise HTTPException(status_code=409, detail=f"Approval already {approval.status}.")

    if auth.user_id == approval.user_id:
        raise HTTPException(status_code=403, detail="User cannot approve themselve.")

    if not approval.approver_role in auth.roles:
        raise HTTPException(status_code=403, detail="User is not the approver.")

    session = await store.get_session(approval.session_id)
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

    decided_by=auth.user_id
    # Persist the decision
    _resolved = await store.resolve_approval(
        approval_id=approval_id,
        approved=body.approved,
        decided_by=decided_by,
        patched_args=body.patched_args,
    )

    outcome = {
        "decision": "approved" if body.approved else "rejected",
        "decided_by": decided_by,
        "patched_args": body.patched_args,
    }

    if record is not None:
        # Normal path: server is still running, engine is suspended on the future
        session.approval_set_result(outcome)
    else:
        # Restart path: server restarted, no live future.
        # Inject the tool result directly into history and relaunch the loop.
        tool_result = (
            f"Tool '{approval.tool_name}' executed successfully."
            if body.approved
            else f"Tool '{approval.tool_name}' was rejected by {decided_by}."
        )
        if body.approved:
            from core.mcp.client import mcp_client
            args = body.patched_args or approval.tool_args
            try:
                # Forward the ORIGINAL requester's identity, not the
                # approver's — the live Session is gone after a restart, so
                # this has to come from the persisted approval record (§3.9).
                # The session's servers are passed because the tool cache is
                # empty after a restart and the tool has to be found again.
                tool_result = await mcp_client.call_tool(
                    approval.tool_name, args, session.mcp_servers,
                    user_id=approval.user_id, roles=approval.roles,
                )
            except Exception as e:
                tool_result = f"Tool execution failed: {e}"

        msg = ModelMessage(role=Role.tool, content=tool_result, tool_call_id=approval.call_id)
        session.messages.append(msg)
        await store.add_message(session.session_id, msg)
        session.set_state(SessionState.active)
        session.agent_task = asyncio.create_task(engine.resume(session, store))

    return {"status": "ok", "decision": outcome["decision"]}
