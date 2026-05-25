"""Shared FastAPI dependencies — auth, store, and session resolution."""

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from config import Settings
from core.session import Session
from core.store import SessionStore
from models.agents import AgentRecord

settings = Settings()

_bearer = HTTPBearer()


async def require_auth(credentials: HTTPAuthorizationCredentials = Depends(_bearer)) -> None:
    if credentials.credentials != settings.API_KEY:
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
