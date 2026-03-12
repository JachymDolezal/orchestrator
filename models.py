from pydantic import BaseModel, Field
from typing import Annotated, Literal, Optional, Union, Any
from enum import Enum
from fastapi.encoders import jsonable_encoder
import json


# --- Core message models ---

class Role(str, Enum):
    system = "system"
    user = "user"
    assistant = "assistant"
    tool = "tool"


class ModelMessage(BaseModel):
    role: Role
    content: Optional[str] = None
    tool_calls: Optional[list[dict]] = None   # assistant tool call request
    tool_call_id: Optional[str] = None        # tool result reference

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
    id: int
    role: Role
    content: str
    tool_calls: list[ToolCallInfo] = Field(default_factory=list)
    approval_state: Optional[str] = None


class Session(BaseModel):
    session_id: str
    messages: list[ModelMessage] = Field(default_factory=list)
    ui_messages: list[UIMessage] = Field(default_factory=list)
    state: str = "active"
    pending_tool_call: Optional[ToolCallInfo] = None


# --- SSE base ---

class EventData(BaseModel):
    event: str
    data: Any
    id: str | None = None
    retry: int | None = None

    def to_sse(self) -> str:
        lines = []
        if self.id:
            lines.append(f"id: {self.id}")
        lines.append(f"event: {self.event}")
        encoded_data = jsonable_encoder(self.data)
        lines.append(f"data: {json.dumps(encoded_data)}")
        if self.retry:
            lines.append(f"retry: {self.retry}")
        lines.append("\n")
        return "\n".join(lines)


# --- SSE event payloads ---

class TextDeltaPayload(BaseModel):
    text: str


class ToolCallStartedPayload(BaseModel):
    call_id: str
    tool: str
    args: dict


class ToolCallResultPayload(BaseModel):
    call_id: str
    tool: str
    result: str


class ApprovalRequestPayload(BaseModel):
    request_id: str
    tool: str
    risk: str


class SessionCompletedPayload(BaseModel):
    message: str = ""


class ErrorPayload(BaseModel):
    message: str


# --- SSE event types ---

class TextDeltaEvent(EventData):
    event: Literal["text_delta"] = "text_delta"
    data: TextDeltaPayload


class ToolCallStartedEvent(EventData):
    event: Literal["tool_call.started"] = "tool_call.started"
    data: ToolCallStartedPayload


class ToolCallResultEvent(EventData):
    event: Literal["tool_call.result"] = "tool_call.result"
    data: ToolCallResultPayload


class ApprovalRequestEvent(EventData):
    event: Literal["approval_request.created"] = "approval_request.created"
    data: ApprovalRequestPayload


class SessionCompletedEvent(EventData):
    event: Literal["session.completed"] = "session.completed"
    data: SessionCompletedPayload


class ErrorEvent(EventData):
    event: Literal["error"] = "error"
    data: ErrorPayload


AnyEvent = Annotated[
    Union[
        TextDeltaEvent,
        ToolCallStartedEvent,
        ToolCallResultEvent,
        ApprovalRequestEvent,
        SessionCompletedEvent,
        ErrorEvent,
    ],
    Field(discriminator="event")
]
