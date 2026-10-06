"""
Session store — abstracts over in-memory and PostgreSQL backends.

InMemorySessionStore  — default, no external dependency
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

settings = Settings()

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
    ) -> ApprovalRecord: ...
    async def get_approval(self, approval_id: str) -> ApprovalRecord | None: ...
    async def list_pending_approvals(self, approver_role: str) -> list[ApprovalRecord]: ...
    async def resolve_approval(
        self,
        approval_id: str,
        approved: bool,
        decided_by: str,
        patched_args: dict | None = None,
    ) -> ApprovalRecord | None: ...

    async def get_tool_role_policy(self, tool_name: str) -> ToolPolicyRecord | None: ...
    async def list_tool_role_policies(self) -> list[ToolPolicyRecord]: ...
    async def set_tool_role_policy(
        self,
        tool_name: str,
        allowed_roles: list[str],
        approver_role: str,
        updated_by: str,
    ) -> ToolPolicyRecord: ...
    async def delete_tool_role_policy(self, tool_name: str) -> None: ...


# ── In-memory store ───────────────────────────────────────────────────────────

class InMemorySessionStore:

    def __init__(self) -> None:
        self._sessions: dict[str, Session] = {}
        self._created_at: dict[str, datetime] = {}
        self._approvals: dict[str, ApprovalRecord] = {}
        self._agents: dict[str, AgentRecord] = {}
        self._tool_role_policies: dict[str, ToolPolicyRecord] = {}

    # ── Agent CRUD (in-memory) ────────────────────────────────────────────────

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
        record = AgentRecord(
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
        self._agents[agent_id] = record
        return record

    async def get_agent(self, agent_id: str) -> AgentRecord | None:
        return self._agents.get(agent_id)

    async def list_agents(self) -> list[AgentRecord]:
        return list(self._agents.values())

    async def update_agent(self, agent_id: str, **fields) -> AgentRecord | None:
        record = self._agents.get(agent_id)
        if record is None:
            return None
        allowed = {"name", "system_prompt", "mcp_servers", "model", "metadata", "allowed_roles"}
        for key, value in fields.items():
            if key in allowed:
                setattr(record, key, value)
        record.updated_at = datetime.now(timezone.utc)
        return record

    async def delete_agent(self, agent_id: str) -> None:
        self._agents.pop(agent_id, None)

    # ── Session CRUD (in-memory) ──────────────────────────────────────────────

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
        session = Session(sid)
        session.system_prompt = system_prompt
        session.mcp_servers = mcp_servers or []
        session.model = model
        session.metadata = metadata or {}
        session.user_id = user_id
        session.roles = roles or []
        self._sessions[sid] = session
        self._created_at[sid] = datetime.now(timezone.utc)
        return session

    async def get_session(self, session_id: str) -> Session | None:
        return self._sessions.get(session_id)

    async def list_sessions(self, user_id: str | None = None) -> list[SessionSummary]:
        result = []
        for sid, s in self._sessions.items():
            if user_id is not None and s.user_id != user_id:
                continue
            preview = next(
                (m.content[:120] for m in s.messages if m.role == Role.user and m.content),
                "",
            )
            result.append(SessionSummary(
                session_id=sid,
                state=s.state,
                created_at=self._created_at[sid],
                updated_at=self._created_at[sid],
                message_count=len(s.messages),
                preview=preview,
                user_id=s.user_id,
            ))
        result.sort(key=lambda x: x.updated_at or x.created_at, reverse=True)
        return result

    async def delete_session(self, session_id: str) -> None:
        self._sessions.pop(session_id, None)
        self._created_at.pop(session_id, None)

    async def add_message(self, session_id: str, message: ModelMessage) -> None:
        pass  # in-memory list is managed directly by the caller via session.messages

    async def set_state(self, session_id: str, state: str) -> None:
        session = self._sessions.get(session_id)
        if session is not None:
            session.state = state

    # ── Approval CRUD (in-memory) ─────────────────────────────────────────────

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
    ) -> ApprovalRecord:
        approval_id = str(uuid.uuid4())
        expires_at = None
        if settings.APPROVAL_TIMEOUT_SECONDS:
            expires_at = datetime.now(timezone.utc) + timedelta(seconds=settings.APPROVAL_TIMEOUT_SECONDS)
        record = ApprovalRecord(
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
        )
        self._approvals[approval_id] = record
        return record

    async def get_approval(self, approval_id: str) -> ApprovalRecord | None:
        return self._approvals.get(approval_id)

    async def list_pending_approvals(self, approver_role: str) -> list[ApprovalRecord]:
        return [
            r for r in self._approvals.values()
            if r.status == "pending" and r.approver_role == approver_role
        ]

    async def resolve_approval(
        self,
        approval_id: str,
        approved: bool,
        decided_by: str,
        patched_args: dict | None = None,
    ) -> ApprovalRecord | None:
        record = self._approvals.get(approval_id)
        if record is None or record.status != ApprovalStatus.pending:
            return None
        record.status = ApprovalStatus.approved if approved else ApprovalStatus.rejected
        record.decided_by = decided_by
        record.patched_args = patched_args
        return record

    # ── Tool role policy CRUD (in-memory) ─────────────────────────────────────

    async def get_tool_role_policy(self, tool_name: str) -> ToolPolicyRecord | None:
        return self._tool_role_policies.get(tool_name)

    async def list_tool_role_policies(self) -> list[ToolPolicyRecord]:
        return list(self._tool_role_policies.values())

    async def set_tool_role_policy(
        self,
        tool_name: str,
        allowed_roles: list[str],
        approver_role: str,
        updated_by: str,
    ) -> ToolPolicyRecord:
        record = ToolPolicyRecord(
            tool_name=tool_name,
            allowed_roles=allowed_roles,
            approver_role=approver_role,
            updated_at=datetime.now(timezone.utc),
            updated_by=updated_by,
        )
        self._tool_role_policies[tool_name] = record
        return record

    async def delete_tool_role_policy(self, tool_name: str) -> None:
        self._tool_role_policies.pop(tool_name, None)


# ── PostgreSQL store ──────────────────────────────────────────────────────────

class PostgresSessionStore:

    def __init__(self, database_url: str) -> None:
        from db.database import get_engine
        self._engine = get_engine(database_url)
        # Hot cache: keeps runtime Session objects (asyncio queues/tasks) in memory
        self._cache: dict[str, Session] = {}

    async def init(self) -> None:
        from db.database import init_db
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
                text("SELECT id, state, system_prompt, mcp_servers, model, metadata, user_id, roles FROM sessions WHERE id = :id"),
                {"id": session_id},
            )
            record = row.mappings().first()

        if record is None:
            return None

        session = Session(session_id)
        session.state = record["state"]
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
                    SELECT s.id, s.state, s.created_at, s.updated_at, s.user_id,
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
    ) -> ApprovalRecord:
        approval_id = str(uuid.uuid4())
        expires_at = None
        if settings.APPROVAL_TIMEOUT_SECONDS:
            expires_at = datetime.now(timezone.utc) + timedelta(seconds=settings.APPROVAL_TIMEOUT_SECONDS)
        async with self._engine.begin() as conn:
            await conn.execute(
                text("""
                    INSERT INTO approval_requests
                        (id, session_id, call_id, tool_name, tool_args, risk, approver_role, expires_at, user_id, roles)
                    VALUES
                        (:id, :session_id, :call_id, :tool_name, :tool_args, :risk, :approver_role, :expires_at, :user_id, :roles)
                """),
                {
                    "id": approval_id,
                    "session_id": session_id,
                    "call_id": call_id,
                    "tool_name": tool_name,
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

    async def get_tool_role_policy(self, tool_name: str) -> ToolPolicyRecord | None:
        async with self._engine.connect() as conn:
            rows = await conn.execute(
                text("SELECT * FROM tool_role_policies WHERE tool_name = :tool_name"),
                {"tool_name": tool_name},
            )
            record = rows.mappings().first()
        if record is None:
            return None
        return self._row_to_tool_policy(record)

    async def list_tool_role_policies(self) -> list[ToolPolicyRecord]:
        async with self._engine.connect() as conn:
            rows = await conn.execute(text("SELECT * FROM tool_role_policies ORDER BY tool_name"))
            records = rows.mappings().fetchall()
        return [self._row_to_tool_policy(r) for r in records]

    async def set_tool_role_policy(
        self,
        tool_name: str,
        allowed_roles: list[str],
        approver_role: str,
        updated_by: str,
    ) -> ToolPolicyRecord:
        async with self._engine.begin() as conn:
            await conn.execute(
                text("""
                    INSERT INTO tool_role_policies (tool_name, allowed_roles, approver_role, updated_by)
                    VALUES (:tool_name, :allowed_roles, :approver_role, :updated_by)
                    ON CONFLICT (tool_name) DO UPDATE SET
                        allowed_roles = EXCLUDED.allowed_roles,
                        approver_role = EXCLUDED.approver_role,
                        updated_by = EXCLUDED.updated_by,
                        updated_at = now()
                """),
                {
                    "tool_name": tool_name,
                    "allowed_roles": json.dumps(allowed_roles),
                    "approver_role": approver_role,
                    "updated_by": updated_by,
                },
            )
        return await self.get_tool_role_policy(tool_name)

    async def delete_tool_role_policy(self, tool_name: str) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(
                text("DELETE FROM tool_role_policies WHERE tool_name = :tool_name"),
                {"tool_name": tool_name},
            )

    def _row_to_tool_policy(self, r) -> ToolPolicyRecord:
        allowed_roles = r["allowed_roles"]
        return ToolPolicyRecord(
            tool_name=r["tool_name"],
            allowed_roles=allowed_roles if isinstance(allowed_roles, list) else json.loads(allowed_roles or "[]"),
            approver_role=r["approver_role"] or "",
            updated_at=r["updated_at"],
            updated_by=r["updated_by"],
        )
