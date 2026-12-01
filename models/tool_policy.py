from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


@dataclass
class ToolPolicyRecord:
    """Orchestrator-owned policy for one tool on one MCP server, set by an
    administrator — not parsed from MCP tool descriptions (those only declare a
    risk, see core/mcp/client.py). No row for a (server, tool) means nobody but
    an admin may use it.

    server: the MCP server URL the tool is served from. A tool is identified by
      (server, tool_name): two servers may offer tools of the same name (two
      connectors, two stages of one connector), and each gets its own policy.
      A row with server "" predates per-server policies and applies to nothing.

    allowed_roles: who may use the tool; "*" means any signed-in user.
    approver_role: who decides a high-risk call.
    risk: the administrator's risk tier ("" = none). The tier used is the
      stricter of this and the tool server's declared one (effective_risk).
    approval_timeout: seconds a high-risk call waits for its approver before
      it expires. None = the server default (APPROVAL_TIMEOUT_SECONDS),
      0 = it never expires (the requester can still withdraw it).
    """
    tool_name: str
    server: str = ""
    allowed_roles: list[str] = field(default_factory=list)
    approver_role: str = ""
    risk: str = ""
    approval_timeout: Optional[int] = None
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
