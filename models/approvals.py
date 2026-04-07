from dataclasses import dataclass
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
    decided_by: Optional[str] = None
    patched_args: Optional[dict] = None
    expires_at: Optional[datetime] = None
