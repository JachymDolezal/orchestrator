import logging
import os
from contextlib import asynccontextmanager

import uvicorn
from fastapi import Depends, FastAPI

logging.basicConfig(
    level=getattr(logging, os.environ.get("LOG_LEVEL", "INFO").upper(), logging.INFO),
    format="%(asctime)s %(levelname)-8s %(name)s — %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)

from fastapi.middleware.cors import CORSMiddleware
from api.deps import require_auth
from core.session import Session

from api.routes.agents import router as agents_router
from api.routes.approvals import router as approvals_router
from api.routes.chat import router as chat_router
from api.routes.docs import router as docs_router
from api.routes.packages import router as packages_router
from api.routes.sessions import router as sessions_router
from api.routes.tool_policies import router as tool_policies_router
from config import Settings

settings = Settings()

# Fail closed at startup rather than silently accepting every request:
# either real OIDC is configured, or auth is explicitly (and loudly) disabled.
if not settings.AUTH_DISABLED and not settings.OIDC_ISSUER_URL:
    raise RuntimeError(
        "OIDC_ISSUER_URL is not set and AUTH_DISABLED is not true — "
        "refusing to start with no way to authenticate requests."
    )

if settings.AUTH_DISABLED:
    if settings.HOST_URL not in ("127.0.0.1", "localhost"):
        raise RuntimeError(
            f"AUTH_DISABLED=true requires HOST_URL=127.0.0.1 (got {settings.HOST_URL!r}) — "
            "refusing to bind a non-localhost address with auth disabled."
        )
    log.warning(
        "=" * 70 + "\n"
        "AUTH IS DISABLED — every request is treated as user_id=%r, roles=%r.\n"
        "This must never run outside local development.\n" + "=" * 70,
        settings.AUTH_DISABLED_USER_ID, settings.AUTH_DISABLED_ROLES,
    )

# Separate boundary from user auth: required unconditionally (even with
# AUTH_DISABLED) because it protects orchestrator -> MCP calls, not the
# frontend -> orchestrator boundary. Without it every tool call would send
# no identity assertion at all, and MCP servers would have nothing to scope
# object-level access on (§3.8/§3.9).
if not settings.MCP_IDENTITY_SECRET:
    raise RuntimeError(
        "MCP_IDENTITY_SECRET is not set — the orchestrator cannot sign "
        "identity assertions for MCP tool calls without it."
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.DATABASE_URL:
        from core.store import PostgresSessionStore
        store = PostgresSessionStore(settings.DATABASE_URL)
        await store.init()
        print(f"[db] connected to postgres")
    else:
        from core.store import InMemorySessionStore
        store = InMemorySessionStore()
        print("[db] using in-memory store (DATABASE_URL not set)")

    app.state.store = store
    yield

    if hasattr(store, "close"):
        await store.close()


app = FastAPI(title="Orchestrator", lifespan=lifespan)

# Auth applied globally per router, not opt-in per route — a new endpoint is
# protected by default. packages_router is the one deliberate, documented
# exception (see api/routes/packages.py — npm install can't send a Bearer token).
_auth_dep = [Depends(require_auth)]
app.include_router(agents_router, dependencies=_auth_dep)
app.include_router(chat_router, dependencies=_auth_dep)
app.include_router(sessions_router, dependencies=_auth_dep)
app.include_router(approvals_router, dependencies=_auth_dep)
app.include_router(docs_router, dependencies=_auth_dep)
app.include_router(tool_policies_router, dependencies=_auth_dep)
app.include_router(packages_router)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# MVP: single in-memory session.
# Replace with a session store (PostgreSQL-backed) when persistence is added.
app.state.session = Session("default")

if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host=settings.HOST_URL,
        port=settings.PORT,
        reload=True,
        log_level="info",
    )
