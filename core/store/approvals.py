from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from config import Settings
from core.store._rows import json_list
from models.approvals import ApprovalRecord


class ApprovalRepository:
    """High-risk tool calls waiting for, or decided by, an approver."""

    def __init__(self, engine: AsyncEngine, settings: Settings) -> None:
        self._engine = engine
        self._settings = settings

    async def create(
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

    async def get(self, approval_id: str) -> ApprovalRecord | None:
        async with self._engine.connect() as conn:
            rows = await conn.execute(
                text("SELECT * FROM approval_requests WHERE id = :id"),
                {"id": approval_id},
            )
            record = rows.mappings().first()
        return _row_to_approval(record) if record is not None else None

    async def list_pending(self, approver_role: str) -> list[ApprovalRecord]:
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
        return [_row_to_approval(r) for r in records]

    async def pending_for_session(self, session_id: str) -> ApprovalRecord | None:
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
        return _row_to_approval(record) if record is not None else None

    async def resolve(
        self,
        approval_id: str,
        approved: bool,
        decided_by: str,
        patched_args: dict | None = None,
    ) -> bool:
        """Record an approver's decision on a still-pending approval. False
        when a withdrawal, the expiry or another approver got there first:
        the decision then counts for nothing and the caller must not act on it."""
        status = "approved" if approved else "rejected"
        async with self._engine.begin() as conn:
            result = await conn.execute(
                text("""
                    UPDATE approval_requests
                    SET status = :status, decided_by = :decided_by, decided_at = now(),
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
        return result.rowcount == 1

    async def expire(self, approval_id: str) -> bool:
        """Mark a still-pending approval as timed out. False when a decision
        got there first, so the caller must use that decision instead."""
        async with self._engine.begin() as conn:
            result = await conn.execute(
                text("""
                    UPDATE approval_requests SET status = 'time_out', decided_by = 'system', decided_at = now()
                    WHERE id = :id AND status = 'pending'
                """),
                {"id": approval_id},
            )
        return result.rowcount == 1

    async def withdraw(self, approval_id: str, withdrawn_by: str) -> bool:
        """Mark a still-pending approval as withdrawn by its requester. False
        when a decision or the expiry got there first."""
        async with self._engine.begin() as conn:
            result = await conn.execute(
                text("""
                    UPDATE approval_requests SET status = 'withdrawn', decided_by = :by, decided_at = now()
                    WHERE id = :id AND status = 'pending'
                """),
                {"id": approval_id, "by": withdrawn_by},
            )
        return result.rowcount == 1


def _row_to_approval(r) -> ApprovalRecord:
    return ApprovalRecord(
        id=r["id"], session_id=r["session_id"], call_id=r["call_id"],
        tool_name=r["tool_name"], tool_args=r["tool_args"], risk=r["risk"],
        approver_role=r["approver_role"], status=r["status"],
        created_at=r["created_at"], decided_by=r["decided_by"], decided_at=r["decided_at"],
        patched_args=r["patched_args"], expires_at=r["expires_at"],
        user_id=r["user_id"], roles=json_list(r["roles"]), tool_server=r["tool_server"],
    )
