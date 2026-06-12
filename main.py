import logging
import os
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI

logging.basicConfig(
    level=getattr(logging, os.environ.get("LOG_LEVEL", "INFO").upper(), logging.INFO),
    format="%(asctime)s %(levelname)-8s %(name)s — %(message)s",
    datefmt="%H:%M:%S",
)
from fastapi.middleware.cors import CORSMiddleware
from core.session import Session

from api.routes.agents import router as agents_router
from api.routes.approvals import router as approvals_router
from api.routes.chat import router as chat_router
from api.routes.docs import router as docs_router
from api.routes.packages import router as packages_router
from api.routes.sessions import router as sessions_router
from config import Settings

settings = Settings()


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
app.include_router(agents_router)
app.include_router(chat_router)
app.include_router(sessions_router)
app.include_router(approvals_router)
app.include_router(docs_router)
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
