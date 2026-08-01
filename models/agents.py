from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


@dataclass
class AgentRecord:
    id: str
    name: str
    system_prompt: str
    mcp_servers: list[str]
    model: Optional[str]
    metadata: dict
    created_at: datetime
    updated_at: datetime
    # Which roles may start a session with this agent. Empty = any
    # authenticated user — this is a coarser, separate check from tool-level
    # role policy (§3.6), applied once at session creation.
    allowed_roles: list[str] = field(default_factory=list)
