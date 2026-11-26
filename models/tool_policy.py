from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


@dataclass
class ToolPolicyRecord:
    """Orchestrator-owned policy for one tool, set by an administrator — not
    parsed from MCP tool descriptions (those only declare a risk, see
    core/mcp/client.py). No row for a tool means nobody but an admin may use it.

    allowed_roles: who may use the tool; "*" means any signed-in user.
    approver_role: who decides a high-risk call.
    risk: the administrator's risk tier ("" = none). The tier used is the
      stricter of this and the tool server's declared one (effective_risk).
    """
    tool_name: str
    allowed_roles: list[str] = field(default_factory=list)
    approver_role: str = ""
    risk: str = ""
    updated_at: Optional[datetime] = None
    updated_by: Optional[str] = None


RISK_ORDER = {"low": 0, "medium": 1, "high": 2}
ANY_ROLE = "*"


def effective_risk(declared: str | None, record: "ToolPolicyRecord | None") -> str:
    """The stricter of the tool server's declared risk and the administrator's.
    The tool author can only make a tool stricter, never weaker than the admin
    set it, and the admin cannot lower what the author declared (S4)."""
    declared = declared if declared in RISK_ORDER else "medium"
    admin = record.risk if record is not None and record.risk in RISK_ORDER else declared
    return max(declared, admin, key=RISK_ORDER.__getitem__)
