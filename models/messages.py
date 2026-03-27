from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class Role(str, Enum):
    system = "system"
    user = "user"
    assistant = "assistant"
    tool = "tool"


class ModelMessage(BaseModel):
    """Token-efficient message sent to the LLM."""
    role: Role
    content: Optional[str] = None
    tool_calls: Optional[list[dict]] = None
    tool_call_id: Optional[str] = None

    def to_llm_dict(self) -> dict:
        d: dict = {"role": self.role.value}
        if self.content is not None:
            d["content"] = self.content
        if self.tool_calls is not None:
            d["tool_calls"] = self.tool_calls
        if self.tool_call_id is not None:
            d["tool_call_id"] = self.tool_call_id
        return d


class ToolCallInfo(BaseModel):
    call_id: str
    tool: str
    args: dict


class UIMessage(BaseModel):
    """Rich display message for the frontend."""
    id: int
    role: Role
    content: str
    tool_calls: list[ToolCallInfo] = Field(default_factory=list)
    approval_state: Optional[str] = None
