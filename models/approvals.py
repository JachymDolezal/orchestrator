from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


@dataclass
class ApprovalRecord:
    id: str
    session_id: str
    call_id: str          # tool call ID — needed to build the tool-result message on resume
    tool_name: str
    tool_args: dict
    risk: str
    approver_role: str
    status: str           # pending | approved | rejected | timed_out
    created_at: datetime
    # The ORIGINAL requesting user (not the approver) — needed to forward
    # the correct identity assertion (§3.9) if the tool call resumes after
    # a server restart, when the live Session object is gone.
    user_id: Optional[str] = None
    roles: list = field(default_factory=list)
    decided_by: Optional[str] = None
    patched_args: Optional[dict] = None
    expires_at: Optional[datetime] = None
    # Full policy metadata from the tool's ::policy:: annotation.
    # Not persisted to DB — re-derived from the MCP server on resume.
    tool_metadata: dict = field(default_factory=dict)
