"""Async SQLAlchemy engine and table definitions."""

import json

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

_engine: AsyncEngine | None = None


def get_engine(database_url: str) -> AsyncEngine:
    global _engine
    if _engine is None:
        _engine = create_async_engine(database_url, pool_size=5, max_overflow=10)
    return _engine


_CREATE_STATEMENTS = [
    """
    CREATE TABLE IF NOT EXISTS sessions (
        id          TEXT        PRIMARY KEY,
        state       TEXT        NOT NULL DEFAULT 'active',
        created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS messages (
        id           BIGSERIAL   PRIMARY KEY,
        session_id   TEXT        NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
        role         TEXT        NOT NULL,
        content      TEXT,
        tool_calls   JSONB,
        tool_call_id TEXT,
        created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_messages_session
        ON messages (session_id, id)
    """,
]


async def init_db(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        for stmt in _CREATE_STATEMENTS:
            await conn.execute(text(stmt))


async def close_db(engine: AsyncEngine) -> None:
    await engine.dispose()
