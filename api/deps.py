"""Shared FastAPI dependencies — auth, store, and session resolution."""

from dataclasses import dataclass, field

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from config import Settings
from core.auth.oidc import AuthError, verify_token
from core.auth.roles import get_roles, is_admin_role
from core.session import Session
from core.store import SessionStore
from core.engine.loop import Engine
from models.agents import AgentRecord

settings = Settings()

_bearer = HTTPBearer()


@dataclass
class AuthContext:
    user_id: str
    claims: dict = field(default_factory=dict)
    roles: list[str] = field(default_factory=list)


def is_admin(auth: AuthContext) -> bool:
    return is_admin_role(auth.roles)


def owns_or_admin(resource_user_id: str | None, auth: AuthContext) -> bool:
    """True if `auth` owns a resource with this user_id, or holds the admin
    role. A resource with no recorded owner (resource_user_id is None) is
    NOT treated as owned by everyone — only an admin can reach it."""
    if is_admin(auth):
        return True
    return resource_user_id is not None and resource_user_id == auth.user_id


async def require_auth(
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(_bearer),
) -> AuthContext:
    if settings.AUTH_DISABLED:
        ctx = AuthContext(
            user_id=settings.AUTH_DISABLED_USER_ID,
            roles=settings.AUTH_DISABLED_ROLES,
        )
        request.state.auth = ctx
        return ctx

    try:
        claims = await verify_token(credentials.credentials)
    except AuthError:
        raise HTTPException(status_code=401, detail="Invalid or expired token")

    sub = claims.get("sub")
    if not sub:
        raise HTTPException(status_code=401, detail="Invalid or expired token")

    roles = await get_roles(claims, credentials.credentials)
    ctx = AuthContext(user_id=sub, claims=claims, roles=roles)
    request.state.auth = ctx
    return ctx


def get_store(request: Request) -> SessionStore:
    return request.app.state.store

def get_engine(request: Request) -> Engine:
    return Engine()


async def get_session(
    session_id: str,
    store=Depends(get_store),
    auth: AuthContext = Depends(require_auth),
) -> Session:
    session = await store.get_session(session_id)
    # Same 404 whether the session doesn't exist or the caller doesn't own
    # it — a distinguishing 403 would confirm the session ID is real
    # (enumeration), see docs/security-requirements.md §3.4.
    if session is None or not owns_or_admin(session.user_id, auth):
        raise HTTPException(status_code=404, detail="Session not found.")
    return session


async def get_agent(agent_id: str, store=Depends(get_store)) -> AgentRecord:
    agent = await store.get_agent(agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found.")
    return agent
