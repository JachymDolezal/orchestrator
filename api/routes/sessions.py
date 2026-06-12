from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from api.deps import get_store, require_auth

router = APIRouter(prefix="/sessions", tags=["sessions"])


class CreateSessionRequest(BaseModel):
    session_id: Optional[str] = None
    agent_id: Optional[str] = None
    metadata: dict = {}


@router.post("", status_code=201, dependencies=[Depends(require_auth)])
async def create_session(body: CreateSessionRequest = CreateSessionRequest(), store=Depends(get_store)):
    system_prompt = ""
    mcp_servers: list[str] = []
    model = None

    if body.agent_id:
        agent = await store.get_agent(body.agent_id)
        if agent is None:
            raise HTTPException(status_code=404, detail="Agent not found.")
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
    )
    return {"session_id": session.session_id, "state": session.state, "agent_id": body.agent_id}


@router.get("", dependencies=[Depends(require_auth)])
async def list_sessions(store=Depends(get_store)):
    sessions = await store.list_sessions()
    return [
        {
            "session_id": s.session_id,
            "state": s.state,
            "created_at": s.created_at,
            "updated_at": s.updated_at,
            "message_count": s.message_count,
            "preview": s.preview,
        }
        for s in sessions
    ]


@router.get("/{session_id}", dependencies=[Depends(require_auth)])
async def get_session(session_id: str, store=Depends(get_store)):
    session = await store.get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found.")
    return {
        "session_id": session.session_id,
        "state": session.state,
        "message_count": len(session.messages),
        "messages": [
            {"role": m.role.value, "content": m.content}
            for m in session.messages
            if m.content  # skip tool-call-only messages
        ],
    }


@router.delete("/{session_id}", status_code=204, dependencies=[Depends(require_auth)])
async def delete_session(session_id: str, store=Depends(get_store)):
    session = await store.get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found.")
    await store.delete_session(session_id)
