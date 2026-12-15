"""Shared FastAPI dependencies — auth, store, and session resolution."""

import hashlib
import hmac
from dataclasses import dataclass, field

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from config import get_settings
from core.auth.oidc import AuthError, verify_token
from core.auth.roles import get_roles, is_admin_role
from core.logs import bind as bind_log_context
from core.session import Session
from core.store import Store
from core.engine.loop import Engine
from models.agents import AgentRecord

_bearer = HTTPBearer()


@dataclass
class AuthContext:
    user_id: str
    claims: dict = field(default_factory=dict)
    roles: list[str] = field(default_factory=list)
    # "user" for an OIDC-authenticated person, "service" for a SERVICE_TOKENS caller.
    kind: str = "user"


def _match_service_token(token: str) -> tuple[str, list[str]] | None:
    """Return (name, roles) of the SERVICE_TOKENS entry whose hash matches
    `token`, or None. Every entry is compared, with no early exit, so the
    timing doesn't reveal which entry (if any) matched."""
    digest = hashlib.sha256(token.encode()).hexdigest()
    match = None
    for name, entry in get_settings().SERVICE_TOKENS.items():
        if hmac.compare_digest(digest, entry.sha256):
            match = (name, list(entry.roles))
    return match


def is_admin(auth: AuthContext) -> bool:
    return is_admin_role(auth.roles)


def owns_or_admin(resource_user_id: str | None, auth: AuthContext) -> bool:
    """True if `auth` owns a resource with this user_id, or holds the admin
    role. A resource with no recorded owner (resource_user_id is None) is
    NOT treated as owned by everyone — only an admin can reach it."""
    if is_admin(auth):
        return True
    return resource_user_id is not None and resource_user_id == auth.user_id


def _authenticated(request: Request, ctx: AuthContext) -> AuthContext:
    request.state.auth = ctx
    bind_log_context(user_id=ctx.user_id)
    return ctx


async def require_auth(
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(_bearer),
) -> AuthContext:
    settings = get_settings()
    if settings.AUTH_DISABLED:
        ctx = AuthContext(
            user_id=settings.AUTH_DISABLED_USER_ID,
            roles=settings.AUTH_DISABLED_ROLES,
        )
        return _authenticated(request, ctx)

    # Service tokens are checked first: they are not JWTs, so OIDC would
    # only reject them. The "service:" prefix keeps a service from ever
    # sharing an identity with an OIDC subject.
    service = _match_service_token(credentials.credentials)
    if service is not None:
        name, roles = service
        ctx = AuthContext(user_id=f"service:{name}", roles=roles, kind="service")
        return _authenticated(request, ctx)

    try:
        claims = await verify_token(credentials.credentials)
    except AuthError:
        raise HTTPException(status_code=401, detail="Invalid or expired token")

    sub = claims.get("sub")
    if not sub:
        raise HTTPException(status_code=401, detail="Invalid or expired token")

    roles = await get_roles(claims, credentials.credentials)
    return _authenticated(request, AuthContext(user_id=sub, claims=claims, roles=roles))


def get_store(request: Request) -> Store:
    return request.app.state.store

def get_engine(request: Request) -> Engine:
    return Engine(get_settings())


async def get_session(
    session_id: str,
    store=Depends(get_store),
    auth: AuthContext = Depends(require_auth),
) -> Session:
    session = await store.sessions.get(session_id)
    # Same 404 whether the session doesn't exist or the caller doesn't own
    # it — a distinguishing 403 would confirm the session ID is real
    # (enumeration), see docs/security-requirements.md §3.4.
    if session is None or not owns_or_admin(session.user_id, auth):
        raise HTTPException(status_code=404, detail="Session not found.")
    bind_log_context(session_id=session.session_id)
    return session


async def get_agent(agent_id: str, store=Depends(get_store)) -> AgentRecord:
    agent = await store.agents.get(agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found.")
    return agent
