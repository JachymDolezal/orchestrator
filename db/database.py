"""Async SQLAlchemy engine and table definitions."""

import json
import asyncio
import logging
import time

from sqlalchemy import exc, text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

log = logging.getLogger(__name__)

_engine: AsyncEngine | None = None


def get_engine(database_url: str) -> AsyncEngine:
    global _engine
    if _engine is None:
        _engine = create_async_engine(database_url, pool_size=5, max_overflow=10)
    return _engine


_CREATE_STATEMENTS = [
    """
    CREATE TABLE IF NOT EXISTS agents (
        id            TEXT        PRIMARY KEY,
        name          TEXT        NOT NULL,
        system_prompt TEXT        NOT NULL DEFAULT '',
        mcp_servers   JSONB       NOT NULL DEFAULT '[]',
        model         TEXT,
        metadata      JSONB       NOT NULL DEFAULT '{}',
        allowed_roles JSONB       NOT NULL DEFAULT '[]',
        created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS sessions (
        id            TEXT        PRIMARY KEY,
        state         TEXT        NOT NULL DEFAULT 'active',
        agent_id      TEXT        REFERENCES agents(id) ON DELETE SET NULL,
        user_id       TEXT,
        roles         JSONB       NOT NULL DEFAULT '[]',
        system_prompt TEXT        NOT NULL DEFAULT '',
        mcp_servers   JSONB       NOT NULL DEFAULT '[]',
        model         TEXT,
        metadata      JSONB       NOT NULL DEFAULT '{}',
        created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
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
    """
    CREATE TABLE IF NOT EXISTS approval_requests (
        id            TEXT        PRIMARY KEY,
        session_id    TEXT        NOT NULL,
        call_id       TEXT        NOT NULL,
        tool_name     TEXT        NOT NULL,
        tool_args     JSONB       NOT NULL,
        risk          TEXT        NOT NULL,
        approver_role TEXT        NOT NULL,
        status        TEXT        NOT NULL DEFAULT 'pending',
        decided_by    TEXT,
        patched_args  JSONB,
        user_id       TEXT,
        roles         JSONB       NOT NULL DEFAULT '[]',
        created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
        expires_at    TIMESTAMPTZ
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_approvals_session
        ON approval_requests (session_id)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_approvals_role_status
        ON approval_requests (approver_role, status)
    """,
    """
    CREATE TABLE IF NOT EXISTS tool_role_policies (
        tool_name     TEXT        NOT NULL,
        server        TEXT        NOT NULL DEFAULT '',
        allowed_roles JSONB       NOT NULL DEFAULT '[]',
        approver_role TEXT        NOT NULL DEFAULT '',
        updated_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_by    TEXT
    )
    """,
    # Column migrations — safe to re-run (IF NOT EXISTS)
    "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS agent_id TEXT REFERENCES agents(id) ON DELETE SET NULL",
    "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS system_prompt TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS mcp_servers JSONB NOT NULL DEFAULT '[]'",
    "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS model TEXT",
    "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS metadata JSONB NOT NULL DEFAULT '{}'",
    "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS user_id TEXT",
    "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS roles JSONB NOT NULL DEFAULT '[]'",
    "ALTER TABLE agents ADD COLUMN IF NOT EXISTS allowed_roles JSONB NOT NULL DEFAULT '[]'",
    "CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions (user_id)",
    "ALTER TABLE approval_requests ADD COLUMN IF NOT EXISTS user_id TEXT",
    "ALTER TABLE approval_requests ADD COLUMN IF NOT EXISTS roles JSONB NOT NULL DEFAULT '[]'",
    "ALTER TABLE tool_role_policies ADD COLUMN IF NOT EXISTS risk TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE tool_role_policies ADD COLUMN IF NOT EXISTS approval_timeout INTEGER",
    # A policy is per (server, tool). Rows from before keep server '' and
    # apply to nothing: which server they meant is unknown, and guessing would
    # hand one connector's policy to another's same-named tool.
    "ALTER TABLE tool_role_policies ADD COLUMN IF NOT EXISTS server TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE tool_role_policies DROP CONSTRAINT IF EXISTS tool_role_policies_pkey",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_tool_policies_server_tool ON tool_role_policies (server, tool_name)",
    "ALTER TABLE approval_requests ADD COLUMN IF NOT EXISTS tool_server TEXT NOT NULL DEFAULT ''",
]


async def wait_for_db(engine: AsyncEngine, timeout: float = 60.0) -> None:
    deadline = time.monotonic() + timeout
    delay = 0.5

    while True:
        try:
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            return
        except (OSError, exc.OperationalError, exc.InterfaceError) as e:
            if time.monotonic() + delay > deadline:
                raise
            log.warning("database not ready (%s) - retrying in %.1fs", e.__class__.__name__, delay)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 5.0)





async def init_db(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        for stmt in _CREATE_STATEMENTS:
            await conn.execute(text(stmt))


async def close_db(engine: AsyncEngine) -> None:
    await engine.dispose()
