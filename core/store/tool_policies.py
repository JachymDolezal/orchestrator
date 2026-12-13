from __future__ import annotations

import json

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from core.store._rows import json_list
from models.tool_policy import ToolPolicyRecord


class ToolPolicyRepository:
    """The administrator's policy for each tool, keyed by (server, tool name)."""

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def get(self, server: str, tool_name: str) -> ToolPolicyRecord | None:
        if not server:
            return None  # a policy belongs to a server; '' rows apply to nothing
        async with self._engine.connect() as conn:
            rows = await conn.execute(
                text("SELECT * FROM tool_role_policies WHERE server = :server AND tool_name = :tool_name"),
                {"server": server, "tool_name": tool_name},
            )
            record = rows.mappings().first()
        return _row_to_tool_policy(record) if record is not None else None

    async def list(self) -> list[ToolPolicyRecord]:
        async with self._engine.connect() as conn:
            rows = await conn.execute(text("SELECT * FROM tool_role_policies ORDER BY tool_name, server"))
            records = rows.mappings().fetchall()
        return [_row_to_tool_policy(r) for r in records]

    async def set(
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
        return await self.get(server, tool_name)

    async def delete(self, server: str, tool_name: str) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(
                text("DELETE FROM tool_role_policies WHERE server = :server AND tool_name = :tool_name"),
                {"server": server, "tool_name": tool_name},
            )


def _row_to_tool_policy(r) -> ToolPolicyRecord:
    return ToolPolicyRecord(
        tool_name=r["tool_name"],
        server=r["server"],
        allowed_roles=json_list(r["allowed_roles"]),
        approver_role=r["approver_role"],
        risk=r["risk"],
        approval_timeout=r["approval_timeout"],
        updated_at=r["updated_at"],
        updated_by=r["updated_by"],
    )
