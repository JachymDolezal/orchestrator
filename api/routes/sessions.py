import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from api.deps import AuthContext, get_session as _get_session, get_store, is_admin, require_auth
from core.auth.roles import can_use_agent
from core.session import Session

router = APIRouter(prefix="/sessions", tags=["sessions"])
audit = logging.getLogger("audit.session")


class CreateSessionRequest(BaseModel):
    session_id: Optional[str] = None
    agent_id: Optional[str] = None
    metadata: dict = {}


@router.post("", status_code=201)
async def create_session(
    body: CreateSessionRequest = CreateSessionRequest(),
    store=Depends(get_store),
    auth: AuthContext = Depends(require_auth),
):
    system_prompt = ""
    mcp_servers: list[str] = []
    model = None

    if body.agent_id:
        agent = await store.agents.get(body.agent_id)
        if agent is None:
            raise HTTPException(status_code=404, detail="Agent not found.")
        if not can_use_agent(agent.allowed_roles, auth.roles):
            raise HTTPException(status_code=403, detail="Not allowed to use this agent.")
        system_prompt = agent.system_prompt
        mcp_servers = agent.mcp_servers
        model = agent.model

    session = await store.sessions.create(
        session_id=body.session_id,
        agent_id=body.agent_id,
        system_prompt=system_prompt,
        mcp_servers=mcp_servers,
        model=model,
        metadata=body.metadata,
        user_id=auth.user_id,
        roles=auth.roles,
    )
    return {"session_id": session.session_id, "state": session.state, "agent_id": body.agent_id}


@router.get("")
async def list_sessions(store=Depends(get_store), auth: AuthContext = Depends(require_auth)):
    sessions = await store.sessions.list(user_id=None if is_admin(auth) else auth.user_id)
    return [
        {
            "session_id": s.session_id,
            "state": s.state,
            "user_id": s.user_id,
            "agent_id": s.agent_id,
            "created_at": s.created_at,
            "updated_at": s.updated_at,
            "message_count": s.message_count,
            "preview": s.preview,
        }
        for s in sessions
    ]


@router.get("/{session_id}")
async def get_session_route(session: Session = Depends(_get_session), store=Depends(get_store)):
    return {
        "session_id": session.session_id,
        "state": session.state,
        "user_id": session.user_id,
        "agent_id": session.agent_id,
        "message_count": len(session.messages),
        "messages": [
            {"role": m.role.value, "content": m.content}
            for m in session.messages
            if m.content  # skip tool-call-only messages
        ],
        "pending_approval": await _pending_approval(session, store),
    }


async def _pending_approval(session: Session, store) -> dict | None:
    """The call the session is waiting on, so a chat opened again later (a
    reload, another device) can show it: a high-risk request can wait for
    days, and its requester may withdraw it. A high-risk request is read from
    the store, so it is there after a restart too; a medium-risk confirmation
    lives only in the running session."""
    approval = await store.approvals.pending_for_session(session.session_id)
    if approval is not None:
        return {
            "request_id": approval.id,
            "tool": approval.tool_name,
            "args": approval.tool_args,
            "risk": approval.risk,
            "approver_role": approval.approver_role,
            "created_at": approval.created_at,
            "expires_at": approval.expires_at,
        }
    record, call = session.approval_record, session.pending_tool_call
    if record is not None and record.risk == "medium" and call is not None:
        return {
            "request_id": record.request_id,
            "tool": call.tool,
            "args": call.args,
            "risk": "medium",
            "approver_role": "",
            "created_at": None,
            "expires_at": None,
        }
    return None


@router.delete("/{session_id}", status_code=204)
async def delete_session(
    session: Session = Depends(_get_session),
    store=Depends(get_store),
    auth: AuthContext = Depends(require_auth),
):
    # A running turn could still create an approval request after the check below.
    if session.is_busy():
        raise HTTPException(status_code=409, detail="The session is running.")
    if not await store.sessions.delete(session.session_id):
        raise HTTPException(status_code=409, detail="Withdraw the pending approval request first.")
    audit.info("session=%s deleted owner=%s by=%s", session.session_id, session.user_id, auth.user_id)
