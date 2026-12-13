from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional
from enum import Enum


class ApprovalStatus(str, Enum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"
    time_out = "time_out"
    withdrawn = "withdrawn"

@dataclass
class ApprovalRecord:
    id: str
    session_id: str
    call_id: str
    tool_name: str
    tool_args: dict
    risk: str
    approver_role: str
    status: ApprovalStatus
    created_at: datetime
    # todo refactor and rename him to requestion_user_id
    user_id: Optional[str] = None
    roles: list = field(default_factory=list)
    decided_by: Optional[str] = None
    # When it was closed: decided, withdrawn or expired. None while pending.
    decided_at: Optional[datetime] = None
    patched_args: Optional[dict] = None
    expires_at: Optional[datetime] = None
    # The MCP server the tool is served from: its policy and the server the
    # approved call runs on. "" for a request made before this was recorded.
    tool_server: str = ""
    # Full policy metadata from the tool's ::policy:: annotation.
    # Not persisted to DB — re-derived from the MCP server on resume.
    tool_metadata: dict = field(default_factory=dict)
