"""
Session store — abstracts over in-memory and PostgreSQL backends.

PostgresSessionStore  — requires DATABASE_URL to be set


TODO:
    - split the stores to separate files to deslopify it
    - the postgres store should be refactored to reduce loc and also make it less clunky
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Protocol, runtime_checkable

from sqlalchemy import text

from config import Settings
from core.session import Session
from models.agents import AgentRecord
from models.approvals import ApprovalRecord, ApprovalStatus
from models.messages import ModelMessage, Role
from models.tool_policy import ToolPolicyRecord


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


# ── Protocol ──────────────────────────────────────────────────────────────────

@runtime_checkable
class SessionStore(Protocol):
    async def create_agent(
        self,
        name: str,
        system_prompt: str = "",
        mcp_servers: list[str] | None = None,
        model: str | None = None,
        metadata: dict | None = None,
        allowed_roles: list[str] | None = None,
    ) -> AgentRecord: ...
    async def get_agent(self, agent_id: str) -> AgentRecord | None: ...
    async def list_agents(self) -> list[AgentRecord]: ...
    async def update_agent(self, agent_id: str, **fields) -> AgentRecord | None: ...
    async def delete_agent(self, agent_id: str) -> None: ...

    async def create_session(
        self,
        session_id: str | None = None,
        agent_id: str | None = None,
        system_prompt: str = "",
        mcp_servers: list[str] | None = None,
        model: str | None = None,
        metadata: dict | None = None,
        user_id: str | None = None,
        roles: list[str] | None = None,
    ) -> Session: ...
    async def get_session(self, session_id: str) -> Session | None: ...
    async def list_sessions(self, user_id: str | None = None) -> list[SessionSummary]: ...
    async def delete_session(self, session_id: str) -> None: ...
    async def add_message(self, session_id: str, message: ModelMessage) -> None: ...
    async def set_state(self, session_id: str, state: str) -> None: ...
    async def create_approval(
        self,
        session_id: str,
        call_id: str,
        tool_name: str,
        tool_args: dict,
        risk: str,
        approver_role: str,
        tool_metadata: dict | None = None,
        user_id: str | None = None,
        roles: list[str] | None = None,
        timeout_seconds: int | None = None,
        tool_server: str = "",
    ) -> ApprovalRecord: ...
    async def get_approval(self, approval_id: str) -> ApprovalRecord | None: ...
    async def list_pending_approvals(self, approver_role: str) -> list[ApprovalRecord]: ...
    async def get_pending_approval_for_session(self, session_id: str) -> ApprovalRecord | None: ...
    async def resolve_approval(
        self,
        approval_id: str,
        approved: bool,
        decided_by: str,
        patched_args: dict | None = None,
    ) -> ApprovalRecord | None: ...
    async def expire_approval(self, approval_id: str) -> bool: ...
    async def withdraw_approval(self, approval_id: str, withdrawn_by: str) -> bool: ...

    async def get_tool_role_policy(self, server: str, tool_name: str) -> ToolPolicyRecord | None: ...
    async def list_tool_role_policies(self) -> list[ToolPolicyRecord]: ...
    async def set_tool_role_policy(
        self,
        server: str,
        tool_name: str,
        allowed_roles: list[str],
        approver_role: str,
        updated_by: str,
        risk: str = "",
        approval_timeout: int | None = None,
    ) -> ToolPolicyRecord: ...
    async def delete_tool_role_policy(self, server: str, tool_name: str) -> None: ...


class PostgresSessionStore:

    def __init__(self, database_url: str, settings: Settings) -> None:
        self._settings = settings
        from db.database import get_engine
        self._engine = get_engine(database_url)
        # Hot cache: keeps runtime Session objects (asyncio queues/tasks) in memory
        self._cache: dict[str, Session] = {}

    async def init(self) -> None:
        from db.database import init_db, wait_for_db
        await wait_for_db(self._engine)
        await init_db(self._engine)

    async def close(self) -> None:
        from db.database import close_db
        await close_db(self._engine)

    # ── Agent CRUD (postgres) ─────────────────────────────────────────────────

    async def create_agent(
        self,
        name: str,
        system_prompt: str = "",
        mcp_servers: list[str] | None = None,
        model: str | None = None,
        metadata: dict | None = None,
        allowed_roles: list[str] | None = None,
    ) -> AgentRecord:
        agent_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc)
        async with self._engine.begin() as conn:
            await conn.execute(
                text("""
                    INSERT INTO agents (id, name, system_prompt, mcp_servers, model, metadata, allowed_roles)
                    VALUES (:id, :name, :system_prompt, :mcp_servers, :model, :metadata, :allowed_roles)
                """),
                {
                    "id": agent_id,
                    "name": name,
                    "system_prompt": system_prompt,
                    "mcp_servers": json.dumps(mcp_servers or []),
                    "model": model,
                    "metadata": json.dumps(metadata or {}),
                    "allowed_roles": json.dumps(allowed_roles or []),
                },
            )
        return AgentRecord(
            id=agent_id,
            name=name,
            system_prompt=system_prompt,
            mcp_servers=mcp_servers or [],
            model=model,
            metadata=metadata or {},
            allowed_roles=allowed_roles or [],
            created_at=now,
            updated_at=now,
        )

    async def get_agent(self, agent_id: str) -> AgentRecord | None:
        async with self._engine.connect() as conn:
            row = await conn.execute(
                text("SELECT * FROM agents WHERE id = :id"),
                {"id": agent_id},
            )
            record = row.mappings().first()
        if record is None:
            return None
        return self._row_to_agent(record)

    async def list_agents(self) -> list[AgentRecord]:
        async with self._engine.connect() as conn:
            rows = await conn.execute(text("SELECT * FROM agents ORDER BY created_at DESC"))
            records = rows.mappings().fetchall()
        return [self._row_to_agent(r) for r in records]

    async def update_agent(self, agent_id: str, **fields) -> AgentRecord | None:
        allowed = {"name", "system_prompt", "mcp_servers", "model", "metadata", "allowed_roles"}
        updates = {k: v for k, v in fields.items() if k in allowed}
        if not updates:
            return await self.get_agent(agent_id)
        json_fields = {"mcp_servers", "metadata", "allowed_roles"}
        set_clause = ", ".join(
            f"{k} = :{k}" for k in updates
        ) + ", updated_at = now()"
        params: dict = {"id": agent_id}
        for k, v in updates.items():
            params[k] = json.dumps(v) if k in json_fields else v
        async with self._engine.begin() as conn:
            await conn.execute(
                text(f"UPDATE agents SET {set_clause} WHERE id = :id"),
                params,
            )
        return await self.get_agent(agent_id)

    async def delete_agent(self, agent_id: str) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(text("DELETE FROM agents WHERE id = :id"), {"id": agent_id})

    def _row_to_agent(self, r) -> AgentRecord:
        allowed_roles = r["allowed_roles"] if "allowed_roles" in r.keys() else []
        return AgentRecord(
            id=r["id"],
            name=r["name"],
            system_prompt=r["system_prompt"],
            mcp_servers=r["mcp_servers"] if isinstance(r["mcp_servers"], list) else json.loads(r["mcp_servers"]),
            model=r["model"],
            metadata=r["metadata"] if isinstance(r["metadata"], dict) else json.loads(r["metadata"]),
            allowed_roles=allowed_roles if isinstance(allowed_roles, list) else json.loads(allowed_roles or "[]"),
            created_at=r["created_at"],
            updated_at=r["updated_at"],
        )

    # ── Session CRUD (postgres) ───────────────────────────────────────────────

    async def create_session(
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

    async def get_session(self, session_id: str) -> Session | None:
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
        mcp = record["mcp_servers"]
        session.mcp_servers = mcp if isinstance(mcp, list) else json.loads(mcp or "[]")
        session.model = record["model"]
        meta = record["metadata"]
        session.metadata = meta if isinstance(meta, dict) else json.loads(meta or "{}")
        session.user_id = record["user_id"]
        roles = record["roles"]
        session.roles = roles if isinstance(roles, list) else json.loads(roles or "[]")
        session.messages = await self._load_messages(session_id)
        self._cache[session_id] = session
        return session

    async def list_sessions(self, user_id: str | None = None) -> list[SessionSummary]:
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

    async def delete_session(self, session_id: str) -> None:
        self._cache.pop(session_id, None)
        async with self._engine.begin() as conn:
            await conn.execute(
                text("DELETE FROM sessions WHERE id = :id"),
                {"id": session_id},
            )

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

    # ── Approval CRUD (postgres) ──────────────────────────────────────────────

    async def create_approval(
        self,
        session_id: str,
        call_id: str,
        tool_name: str,
        tool_args: dict,
        risk: str,
        approver_role: str,
        tool_metadata: dict | None = None,
        user_id: str | None = None,
        roles: list[str] | None = None,
        timeout_seconds: int | None = None,
        tool_server: str = "",
    ) -> ApprovalRecord:
        """timeout_seconds: the tool's own approval timeout from its policy;
        None falls back to APPROVAL_TIMEOUT_SECONDS, 0 means it never expires."""
        approval_id = str(uuid.uuid4())
        if timeout_seconds is None:
            timeout_seconds = self._settings.APPROVAL_TIMEOUT_SECONDS
        expires_at = None
        if timeout_seconds:
            expires_at = datetime.now(timezone.utc) + timedelta(seconds=timeout_seconds)
        async with self._engine.begin() as conn:
            await conn.execute(
                text("""
                    INSERT INTO approval_requests
                        (id, session_id, call_id, tool_name, tool_server, tool_args, risk, approver_role,
                         expires_at, user_id, roles)
                    VALUES
                        (:id, :session_id, :call_id, :tool_name, :tool_server, :tool_args, :risk, :approver_role,
                         :expires_at, :user_id, :roles)
                """),
                {
                    "id": approval_id,
                    "session_id": session_id,
                    "call_id": call_id,
                    "tool_name": tool_name,
                    "tool_server": tool_server,
                    "tool_args": json.dumps(tool_args),
                    "risk": risk,
                    "approver_role": approver_role,
                    "expires_at": expires_at,
                    "user_id": user_id,
                    "roles": json.dumps(roles or []),
                },
            )
        return ApprovalRecord(
            id=approval_id,
            session_id=session_id,
            call_id=call_id,
            tool_name=tool_name,
            tool_args=tool_args,
            risk=risk,
            approver_role=approver_role,
            status="pending",
            created_at=datetime.now(timezone.utc),
            expires_at=expires_at,
            tool_metadata=tool_metadata or {},
            user_id=user_id,
            roles=roles or [],
            tool_server=tool_server,
        )

    async def get_approval(self, approval_id: str) -> ApprovalRecord | None:
        async with self._engine.connect() as conn:
            rows = await conn.execute(
                text("SELECT * FROM approval_requests WHERE id = :id"),
                {"id": approval_id},
            )
            record = rows.mappings().first()
        if record is None:
            return None
        return self._row_to_approval(record)

    async def list_pending_approvals(self, approver_role: str) -> list[ApprovalRecord]:
        async with self._engine.connect() as conn:
            rows = await conn.execute(
                text("""
                    SELECT * FROM approval_requests
                    WHERE approver_role = :role AND status = 'pending'
                    ORDER BY created_at
                """),
                {"role": approver_role},
            )
            records = rows.mappings().fetchall()
        return [self._row_to_approval(r) for r in records]

    async def get_pending_approval_for_session(self, session_id: str) -> ApprovalRecord | None:
        """The session's high-risk request still waiting for a decision, if any."""
        async with self._engine.connect() as conn:
            rows = await conn.execute(
                text("""
                    SELECT * FROM approval_requests
                    WHERE session_id = :sid AND status = 'pending'
                    ORDER BY created_at DESC LIMIT 1
                """),
                {"sid": session_id},
            )
            record = rows.mappings().first()
        return self._row_to_approval(record) if record is not None else None

    def _row_to_approval(self, r) -> ApprovalRecord:
        roles = r["roles"] if "roles" in r.keys() else []
        return ApprovalRecord(
            id=r["id"], session_id=r["session_id"], call_id=r["call_id"],
            tool_name=r["tool_name"], tool_args=r["tool_args"], risk=r["risk"],
            approver_role=r["approver_role"], status=r["status"],
            created_at=r["created_at"], decided_by=r["decided_by"],
            patched_args=r["patched_args"], expires_at=r["expires_at"],
            user_id=r["user_id"] if "user_id" in r.keys() else None,
            roles=roles if isinstance(roles, list) else json.loads(roles or "[]"),
            tool_server=r["tool_server"] if "tool_server" in r.keys() else "",
        )

    async def resolve_approval(
        self,
        approval_id: str,
        approved: bool,
        decided_by: str,
        patched_args: dict | None = None,
    ) -> ApprovalRecord | None:
        status = "approved" if approved else "rejected"
        async with self._engine.begin() as conn:
            await conn.execute(
                text("""
                    UPDATE approval_requests
                    SET status = :status, decided_by = :decided_by,
                        patched_args = :patched_args
                    WHERE id = :id AND status = 'pending'
                """),
                {
                    "id": approval_id,
                    "status": status,
                    "decided_by": decided_by,
                    "patched_args": json.dumps(patched_args) if patched_args else None,
                },
            )
        return await self.get_approval(approval_id)

    async def expire_approval(self, approval_id: str) -> bool:
        """Mark a still-pending approval as timed out. False when a decision
        got there first, so the caller must use that decision instead."""
        async with self._engine.begin() as conn:
            result = await conn.execute(
                text("""
                    UPDATE approval_requests SET status = 'time_out'
                    WHERE id = :id AND status = 'pending'
                """),
                {"id": approval_id},
            )
        return result.rowcount == 1

    async def withdraw_approval(self, approval_id: str, withdrawn_by: str) -> bool:
        """Mark a still-pending approval as withdrawn by its requester. False
        when a decision or the expiry got there first."""
        async with self._engine.begin() as conn:
            result = await conn.execute(
                text("""
                    UPDATE approval_requests SET status = 'withdrawn', decided_by = :by
                    WHERE id = :id AND status = 'pending'
                """),
                {"id": approval_id, "by": withdrawn_by},
            )
        return result.rowcount == 1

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

    # ── Tool role policy CRUD (postgres) ──────────────────────────────────────

    async def get_tool_role_policy(self, server: str, tool_name: str) -> ToolPolicyRecord | None:
        if not server:
            return None  # a policy belongs to a server; '' rows apply to nothing
        async with self._engine.connect() as conn:
            rows = await conn.execute(
                text("SELECT * FROM tool_role_policies WHERE server = :server AND tool_name = :tool_name"),
                {"server": server, "tool_name": tool_name},
            )
            record = rows.mappings().first()
        if record is None:
            return None
        return self._row_to_tool_policy(record)

    async def list_tool_role_policies(self) -> list[ToolPolicyRecord]:
        async with self._engine.connect() as conn:
            rows = await conn.execute(text("SELECT * FROM tool_role_policies ORDER BY tool_name, server"))
            records = rows.mappings().fetchall()
        return [self._row_to_tool_policy(r) for r in records]

    async def set_tool_role_policy(
        self,
        server: str,
        tool_name: str,
        allowed_roles: list[str],
        approver_role: str,
        updated_by: str,
        risk: str = "",
        approval_timeout: int | None = None,
    ) -> ToolPolicyRecord:
        if not server:
            raise ValueError("a tool policy needs the server the tool is served from")
        async with self._engine.begin() as conn:
            await conn.execute(
                text("""
                    INSERT INTO tool_role_policies
                        (server, tool_name, allowed_roles, approver_role, risk, approval_timeout, updated_by)
                    VALUES (:server, :tool_name, :allowed_roles, :approver_role, :risk, :approval_timeout, :updated_by)
                    ON CONFLICT (server, tool_name) DO UPDATE SET
                        allowed_roles = EXCLUDED.allowed_roles,
                        approver_role = EXCLUDED.approver_role,
                        risk = EXCLUDED.risk,
                        approval_timeout = EXCLUDED.approval_timeout,
                        updated_by = EXCLUDED.updated_by,
                        updated_at = now()
                """),
                {
                    "server": server,
                    "tool_name": tool_name,
                    "allowed_roles": json.dumps(allowed_roles),
                    "approver_role": approver_role,
                    "risk": risk,
                    "approval_timeout": approval_timeout,
                    "updated_by": updated_by,
                },
            )
        return await self.get_tool_role_policy(server, tool_name)

    async def delete_tool_role_policy(self, server: str, tool_name: str) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(
                text("DELETE FROM tool_role_policies WHERE server = :server AND tool_name = :tool_name"),
                {"server": server, "tool_name": tool_name},
            )

    def _row_to_tool_policy(self, r) -> ToolPolicyRecord:
        allowed_roles = r["allowed_roles"]
        return ToolPolicyRecord(
            tool_name=r["tool_name"],
            server=r["server"] if "server" in r.keys() else "",
            allowed_roles=allowed_roles if isinstance(allowed_roles, list) else json.loads(allowed_roles or "[]"),
            approver_role=r["approver_role"] or "",
            risk=r["risk"] or "",
            approval_timeout=r["approval_timeout"] if "approval_timeout" in r.keys() else None,
            updated_at=r["updated_at"],
            updated_by=r["updated_by"],
        )
