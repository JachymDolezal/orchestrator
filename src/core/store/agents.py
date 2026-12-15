from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from core.store._rows import json_dict, json_list
from models.agents import AgentRecord

_UPDATABLE = {"name", "system_prompt", "mcp_servers", "model", "metadata", "allowed_roles"}
_JSON_FIELDS = {"mcp_servers", "metadata", "allowed_roles"}


class AgentRepository:

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def create(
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

    async def get(self, agent_id: str) -> AgentRecord | None:
        async with self._engine.connect() as conn:
            row = await conn.execute(
                text("SELECT * FROM agents WHERE id = :id"),
                {"id": agent_id},
            )
            record = row.mappings().first()
        return _row_to_agent(record) if record is not None else None

    async def list(self) -> list[AgentRecord]:
        async with self._engine.connect() as conn:
            rows = await conn.execute(text("SELECT * FROM agents ORDER BY created_at DESC"))
            records = rows.mappings().fetchall()
        return [_row_to_agent(r) for r in records]

    async def update(self, agent_id: str, **fields) -> AgentRecord | None:
        updates = {k: v for k, v in fields.items() if k in _UPDATABLE}
        if not updates:
            return await self.get(agent_id)
        set_clause = ", ".join(f"{k} = :{k}" for k in updates) + ", updated_at = now()"
        params: dict = {"id": agent_id}
        for k, v in updates.items():
            params[k] = json.dumps(v) if k in _JSON_FIELDS else v
        async with self._engine.begin() as conn:
            await conn.execute(
                text(f"UPDATE agents SET {set_clause} WHERE id = :id"),
                params,
            )
        return await self.get(agent_id)

    async def delete(self, agent_id: str) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(text("DELETE FROM agents WHERE id = :id"), {"id": agent_id})


def _row_to_agent(r) -> AgentRecord:
    return AgentRecord(
        id=r["id"],
        name=r["name"],
        system_prompt=r["system_prompt"],
        mcp_servers=json_list(r["mcp_servers"]),
        model=r["model"],
        metadata=json_dict(r["metadata"]),
        allowed_roles=json_list(r["allowed_roles"]),
        created_at=r["created_at"],
        updated_at=r["updated_at"],
    )
