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
    allowed_roles: list[str] = field(default_factory=list)
