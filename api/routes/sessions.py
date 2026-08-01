from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from api.deps import AuthContext, get_session as _get_session, get_store, is_admin, require_auth
from core.session import Session

router = APIRouter(prefix="/sessions", tags=["sessions"])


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
        agent = await store.get_agent(body.agent_id)
        if agent is None:
            raise HTTPException(status_code=404, detail="Agent not found.")
        if agent.allowed_roles and not is_admin(auth) and not (set(agent.allowed_roles) & set(auth.roles)):
            raise HTTPException(status_code=403, detail="Not allowed to use this agent.")
        system_prompt = agent.system_prompt
        mcp_servers = agent.mcp_servers
        model = agent.model

    session = await store.create_session(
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
    sessions = await store.list_sessions(user_id=None if is_admin(auth) else auth.user_id)
    return [
        {
            "session_id": s.session_id,
            "state": s.state,
            "user_id": s.user_id,
            "created_at": s.created_at,
            "updated_at": s.updated_at,
            "message_count": s.message_count,
            "preview": s.preview,
        }
        for s in sessions
    ]


@router.get("/{session_id}")
async def get_session_route(session: Session = Depends(_get_session)):
    return {
        "session_id": session.session_id,
        "state": session.state,
        "user_id": session.user_id,
        "message_count": len(session.messages),
        "messages": [
            {"role": m.role.value, "content": m.content}
            for m in session.messages
            if m.content  # skip tool-call-only messages
        ],
    }


@router.delete("/{session_id}", status_code=204)
async def delete_session(session: Session = Depends(_get_session), store=Depends(get_store)):
    await store.delete_session(session.session_id)
