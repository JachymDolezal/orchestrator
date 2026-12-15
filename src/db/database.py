"""Async SQLAlchemy engine and the database schema."""

import asyncio
import logging
import time

from sqlalchemy import exc, text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from core.session import SessionState
from models.approvals import ApprovalStatus
from models.messages import Role
from models.tool_policy import RISK_ORDER

log = logging.getLogger(__name__)


def make_engine(database_url: str) -> AsyncEngine:
    """A new engine (connection pool) for this URL. Its owner disposes of it
    with close_db; nothing here keeps a reference."""
    return create_async_engine(database_url, pool_size=5, max_overflow=10)


def _one_of(values) -> str:
    """SQL list of the values a CHECK allows, taken from the Python enum (or
    dict) that defines them, so the schema and the code cannot drift apart."""
    return "(" + ", ".join(f"'{getattr(v, 'value', v)}'" for v in values) + ")"


# The whole schema. Run on every start; IF NOT EXISTS makes that a no-op for a
# database that has it. It changes nothing in an existing table: a database
# made by an older version must be recreated (there are no migrations).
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
    # system_prompt, mcp_servers and model are the agent's, copied when the
    # session starts: changing or deleting the agent never changes a session.
    f"""
    CREATE TABLE IF NOT EXISTS sessions (
        id            TEXT        PRIMARY KEY,
        state         TEXT        NOT NULL DEFAULT 'active' CHECK (state IN {_one_of(SessionState)}),
        agent_id      TEXT        REFERENCES agents(id) ON DELETE SET NULL,
        user_id       TEXT,
        roles         JSONB       NOT NULL DEFAULT '[]',
        system_prompt TEXT        NOT NULL DEFAULT '',
        mcp_servers   JSONB       NOT NULL DEFAULT '[]',
        model         TEXT,
        metadata      JSONB       NOT NULL DEFAULT '{{}}',
        created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions (user_id)",
    f"""
    CREATE TABLE IF NOT EXISTS messages (
        id           BIGSERIAL   PRIMARY KEY,
        session_id   TEXT        NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
        role         TEXT        NOT NULL CHECK (role IN {_one_of(Role)}),
        content      TEXT,
        tool_calls   JSONB,
        tool_call_id TEXT,
        created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_messages_session ON messages (session_id, id)",
    # user_id and roles are the requester's, so an approved call runs as them
    # even after a restart. decided_at is set by whatever closed the request
    # (a decision, a withdrawal or the expiry); decided_by by all but the expiry.
    f"""
    CREATE TABLE IF NOT EXISTS approval_requests (
        id            TEXT        PRIMARY KEY,
        session_id    TEXT        NOT NULL,
        call_id       TEXT        NOT NULL,
        tool_name     TEXT        NOT NULL,
        tool_server   TEXT        NOT NULL DEFAULT '',
        tool_args     JSONB       NOT NULL,
        risk          TEXT        NOT NULL CHECK (risk IN {_one_of(RISK_ORDER)}),
        approver_role TEXT        NOT NULL,
        status        TEXT        NOT NULL DEFAULT 'pending' CHECK (status IN {_one_of(ApprovalStatus)}),
        decided_by    TEXT,
        decided_at    TIMESTAMPTZ,
        patched_args  JSONB,
        user_id       TEXT,
        roles         JSONB       NOT NULL DEFAULT '[]',
        created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
        expires_at    TIMESTAMPTZ
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_approvals_session ON approval_requests (session_id)",
    "CREATE INDEX IF NOT EXISTS idx_approvals_role_status ON approval_requests (approver_role, status)",
    # A policy is per (server, tool): two connectors may serve tools of the
    # same name, and one's policy must never apply to the other's. A row with
    # server '' predates that: it applies to nothing and GET /tools shows it as
    # previous_policy. risk '' means the administrator set no tier (the tool's
    # declared one applies).
    f"""
    CREATE TABLE IF NOT EXISTS tool_role_policies (
        server           TEXT        NOT NULL,
        tool_name        TEXT        NOT NULL,
        allowed_roles    JSONB       NOT NULL DEFAULT '[]',
        approver_role    TEXT        NOT NULL DEFAULT '',
        risk             TEXT        NOT NULL DEFAULT '' CHECK (risk IN {_one_of(['', *RISK_ORDER])}),
        approval_timeout INTEGER,
        updated_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_by       TEXT,
        PRIMARY KEY (server, tool_name)
    )
    """,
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
