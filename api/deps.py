"""Shared FastAPI dependencies — auth, store, and session resolution."""

from typing import Optional

from fastapi import Depends, Header, HTTPException, Request

from config import Settings
from core.session import Session
from core.store import SessionStore
from models.agents import AgentRecord

settings = Settings()


async def require_auth(authorization: Optional[str] = Header(None)) -> None:
    if authorization != f"Bearer {settings.API_KEY}":
        raise HTTPException(status_code=401, detail="Unauthorized")


def get_store(request: Request) -> SessionStore:
    return request.app.state.store


async def get_session(session_id: str, store=Depends(get_store)) -> Session:
    session = await store.get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found.")
    return session


async def get_agent(agent_id: str, store=Depends(get_store)) -> AgentRecord:
    agent = await store.get_agent(agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found.")
    return agent
