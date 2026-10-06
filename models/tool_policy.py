from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


@dataclass
class ToolPolicyRecord:
    """Orchestrator-owned authorization policy for one tool — not parsed
    from MCP tool docstrings (those only declare risk/restricted, see
    core/mcp/client.py). No row for a tool means default-deny."""
    tool_name: str
    allowed_roles: list[str] = field(default_factory=list)
    approver_role: str = ""
    updated_at: Optional[datetime] = None
    updated_by: Optional[str] = None
