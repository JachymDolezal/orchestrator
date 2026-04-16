import json
from typing import Annotated, Any, Literal, Union

from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field


class EventData(BaseModel):
    """Base SSE event. Serialises to the SSE wire format via to_sse()."""
    event: str
    data: Any
    id: str | None = None
    retry: int | None = None

    def to_sse(self) -> str:
        lines = []
        if self.id:
            lines.append(f"id: {self.id}")
        lines.append(f"event: {self.event}")
        lines.append(f"data: {json.dumps(jsonable_encoder(self.data))}")
        if self.retry:
            lines.append(f"retry: {self.retry}")
        lines.append("\n")
        return "\n".join(lines)


# ── Payloads ─────────────────────────────────────────────────────────────────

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
    approver_role: str = ""


class ApprovalResolvedPayload(BaseModel):
    request_id: str
    decision: str   # "approved" | "rejected"
    decided_by: str


class SessionCompletedPayload(BaseModel):
    message: str = ""


class ErrorPayload(BaseModel):
    message: str


# ── Typed events ─────────────────────────────────────────────────────────────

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


class ApprovalResolvedEvent(EventData):
    event: Literal["approval_request.resolved"] = "approval_request.resolved"
    data: ApprovalResolvedPayload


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
        ApprovalResolvedEvent,
        SessionCompletedEvent,
        ErrorEvent,
    ],
    Field(discriminator="event"),
]
