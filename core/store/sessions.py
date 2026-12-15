from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from core.session import Session
from core.store._rows import json_dict, json_list
from models.messages import ModelMessage, Role

_TERMINAL_STATES = frozenset({"completed", "failed", "cancelled", "error"})


@dataclass
class SessionSummary:
    session_id: str
    state: str
    created_at: datetime
    message_count: int = 0
    preview: str = ""
    updated_at: datetime | None = None
    user_id: str | None = None
    agent_id: str | None = None


class SessionRepository:
    """Sessions and their messages. Running sessions also live in a hot cache:
    their Session objects hold asyncio queues and tasks that the database
    cannot, so there must be exactly one repository per process."""

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine
        self._cache: dict[str, Session] = {}

    async def create(
        self,
        session_id: str | None = None,
        agent_id: str | None = None,
        system_prompt: str = "",
        mcp_servers: list[str] | None = None,
        model: str | None = None,
        metadata: dict | None = None,
        user_id: str | None = None,
        roles: list[str] | None = None,
    ) -> Session:
        sid = session_id or str(uuid.uuid4())
        async with self._engine.begin() as conn:
            await conn.execute(
                text("""
                    INSERT INTO sessions (id, state, agent_id, system_prompt, mcp_servers, model, metadata, user_id, roles)
                    VALUES (:id, 'active', :agent_id, :system_prompt, :mcp_servers, :model, :metadata, :user_id, :roles)
                """),
                {
                    "id": sid,
                    "agent_id": agent_id,
                    "system_prompt": system_prompt,
                    "mcp_servers": json.dumps(mcp_servers or []),
                    "model": model,
                    "metadata": json.dumps(metadata or {}),
                    "user_id": user_id,
                    "roles": json.dumps(roles or []),
                },
            )
        session = Session(sid)
        session.agent_id = agent_id
        session.system_prompt = system_prompt
        session.mcp_servers = mcp_servers or []
        session.model = model
        session.metadata = metadata or {}
        session.user_id = user_id
        session.roles = roles or []
        self._cache[sid] = session
        return session

    async def get(self, session_id: str) -> Session | None:
        # Return from hot cache if available (running session)
        if session_id in self._cache:
            return self._cache[session_id]

        # Otherwise load from DB (e.g. after restart)
        async with self._engine.connect() as conn:
            row = await conn.execute(
                text("SELECT id, state, agent_id, system_prompt, mcp_servers, model, metadata, user_id, roles FROM sessions WHERE id = :id"),
                {"id": session_id},
            )
            record = row.mappings().first()

        if record is None:
            return None

        session = Session(session_id)
        session.state = record["state"]
        session.agent_id = record["agent_id"]
        session.system_prompt = record["system_prompt"] or ""
        session.mcp_servers = json_list(record["mcp_servers"])
        session.model = record["model"]
        session.metadata = json_dict(record["metadata"])
        session.user_id = record["user_id"]
        session.roles = json_list(record["roles"])
        session.messages = await self._load_messages(session_id)
        self._cache[session_id] = session
        return session

    async def list(self, user_id: str | None = None) -> list[SessionSummary]:
        where_clause = "WHERE s.user_id = :user_id" if user_id is not None else ""
        async with self._engine.connect() as conn:
            rows = await conn.execute(
                text(f"""
                    SELECT s.id, s.state, s.created_at, s.updated_at, s.user_id, s.agent_id,
                           COUNT(m.id) AS message_count,
                           (
                               SELECT content FROM messages
                               WHERE session_id = s.id AND role = 'user' AND content IS NOT NULL
                               ORDER BY id LIMIT 1
                           ) AS preview
                    FROM sessions s
                    LEFT JOIN messages m ON m.session_id = s.id
                    {where_clause}
                    GROUP BY s.id
                    ORDER BY s.updated_at DESC NULLS LAST, s.created_at DESC
                    LIMIT 100
                """),
                {"user_id": user_id} if user_id is not None else {},
            )
        return [
            SessionSummary(
                session_id=r["id"],
                state=r["state"],
                created_at=r["created_at"],
                updated_at=r["updated_at"],
                message_count=r["message_count"],
                preview=r["preview"] or "",
                user_id=r["user_id"],
                agent_id=r["agent_id"],
            )
            for r in rows.mappings()
        ]

    async def delete(self, session_id: str) -> bool:
        """False when the session has a pending approval request: deleting it
        would leave that request with no session to decide it in."""
        async with self._engine.begin() as conn:
            result = await conn.execute(
                text("""
                    DELETE FROM sessions WHERE id = :id
                    AND NOT EXISTS (
                        SELECT 1 FROM approval_requests
                        WHERE session_id = :id AND status = 'pending'
                    )
                """),
                {"id": session_id},
            )
        if result.rowcount != 1:
            return False
        self._cache.pop(session_id, None)
        return True

    async def add_message(self, session_id: str, message: ModelMessage) -> None:
        # In-memory list is managed by the caller — only persist to DB here
        async with self._engine.begin() as conn:
            await conn.execute(
                text("""
                    INSERT INTO messages (session_id, role, content, tool_calls, tool_call_id)
                    VALUES (:session_id, :role, :content, :tool_calls, :tool_call_id)
                """),
                {
                    "session_id": session_id,
                    "role": message.role.value,
                    "content": message.content,
                    "tool_calls": json.dumps(message.tool_calls) if message.tool_calls else None,
                    "tool_call_id": message.tool_call_id,
                },
            )
            await conn.execute(
                text("UPDATE sessions SET updated_at = now() WHERE id = :id"),
                {"id": session_id},
            )

    async def set_state(self, session_id: str, state: str) -> None:
        if session_id in self._cache:
            self._cache[session_id].state = state
        async with self._engine.begin() as conn:
            await conn.execute(
                text("UPDATE sessions SET state = :state, updated_at = now() WHERE id = :id"),
                {"state": state, "id": session_id},
            )
        # Evict completed/errored sessions — they're fully persisted; no need to
        # hold runtime objects (asyncio queues, task refs) in memory any longer.
        if state in _TERMINAL_STATES:
            self._cache.pop(session_id, None)

    async def _load_messages(self, session_id: str) -> list[ModelMessage]:
        async with self._engine.connect() as conn:
            rows = await conn.execute(
                text("""
                    SELECT role, content, tool_calls, tool_call_id
                    FROM messages WHERE session_id = :sid ORDER BY id
                """),
                {"sid": session_id},
            )
            # fetchall() while connection is still open; asyncpg deserialises
            # JSONB columns to Python objects automatically — no json.loads needed
            records = rows.mappings().fetchall()
        return [
            ModelMessage(
                role=Role(r["role"]),
                content=r["content"],
                tool_calls=r["tool_calls"] if r["tool_calls"] else None,
                tool_call_id=r["tool_call_id"],
            )
            for r in records
        ]
