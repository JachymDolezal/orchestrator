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
from api.routes.tool_policies import router as tool_policies_router, tools_router
from api.routes.health import router as health_router
from api.routes.identity import router as identity_router
from config import get_settings
from core.auth.oidc import accepted_issuers

settings = get_settings()

# Fail closed at startup rather than silently accepting every request:
# either real OIDC is configured, or auth is explicitly (and loudly) disabled.
if not settings.AUTH_DISABLED and not accepted_issuers():
    raise RuntimeError(
        "Neither OIDC_ISSUER_URLS nor OIDC_ISSUER_URL is set and AUTH_DISABLED is not true — "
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

if not settings.AUTH_DISABLED:
    log.info("accepting tokens from: %s (roles: %s)", ", ".join(accepted_issuers()), settings.AUTH_PROVIDER)
    if not settings.OIDC_AUDIENCE:
        raise RuntimeError(
            "OIDC_AUDIENCE is not set — tokens the same provider issued for "
            "other clients would be accepted. Set it to the audience the "
            "provider puts in tokens for this API."
        )
    if settings.AUTH_PROVIDER == "groups" and not settings.ADMIN_GROUP:
        log.warning("ADMIN_GROUP is not set — no signed-in person is an orchestrator admin.")

if settings.WEBHOOK_URL and not settings.WEBHOOK_SECRET:
    raise RuntimeError(
        "WEBHOOK_URL is set but WEBHOOK_SECRET is not — approval webhooks "
        "would be unsigned, so receivers could not reject forged ones."
    )

if settings.SERVICE_TOKENS:
    log.info("service tokens configured for: %s", ", ".join(sorted(settings.SERVICE_TOKENS)))

# Fails at startup when MCP_IDENTITY_PRIVATE_KEY is missing or not an EC
# P-256 key: the orchestrator cannot sign identities for tool calls without it.
from core.mcp.identity import signing_key  # noqa: E402

signing_key()


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.DATABASE_URL:
        from core.store import PostgresSessionStore
        store = PostgresSessionStore(settings.DATABASE_URL, settings)
        await store.init()
        print(f"[db] connected to postgres")
    else:
        raise RuntimeError("Databse not configured")

    app.state.store = store
    yield

    if hasattr(store, "close"):
        await store.close()


app = FastAPI(title="Orchestrator", lifespan=lifespan)

_auth_dep = [Depends(require_auth)]
app.include_router(agents_router, dependencies=_auth_dep)
app.include_router(chat_router, dependencies=_auth_dep)
app.include_router(sessions_router, dependencies=_auth_dep)
app.include_router(approvals_router, dependencies=_auth_dep)
app.include_router(docs_router, dependencies=_auth_dep)
app.include_router(tool_policies_router, dependencies=_auth_dep)
app.include_router(tools_router, dependencies=_auth_dep)
app.include_router(packages_router)
app.include_router(health_router)
app.include_router(identity_router)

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
