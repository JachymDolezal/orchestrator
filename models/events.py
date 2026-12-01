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
    args: dict
    call_id: str
    risk: str
    approver_role: str = ""


class ApprovalResolvedPayload(BaseModel):
    request_id: str
    decision: str   # "approved" | "rejected" | "time_out" | "withdrawn"
    decided_by: str


class SessionCompletedPayload(BaseModel):
    message: str = ""


class ErrorPayload(BaseModel):
    message: str


# ── Plan payloads ─────────────────────────────────────────────────────────────

class PlanCreatedPayload(BaseModel):
    plan_id: str
    goal: str
    steps: list[dict]  # [{id, description}]


class PlanStepStartedPayload(BaseModel):
    plan_id: str
    step_id: str
    description: str


class PlanStepCompletedPayload(BaseModel):
    plan_id: str
    step_id: str


class PlanStepFailedPayload(BaseModel):
    plan_id: str
    step_id: str
    reason: str


class PlanFailedPayload(BaseModel):
    plan_id: str
    message: str


class PlanCancelledPayload(BaseModel):
    plan_id: str


class SessionCancelledPayload(BaseModel):
    pass


class SessionAwaitingInputPayload(BaseModel):
    question: str


class SessionIterationLimitPayload(BaseModel):
    message: str = "This conversation has reached its iteration limit. Please start a new chat to continue."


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


# ── Plan events ───────────────────────────────────────────────────────────────

class PlanCreatedEvent(EventData):
    event: Literal["plan.created"] = "plan.created"
    data: PlanCreatedPayload


class PlanStepStartedEvent(EventData):
    event: Literal["plan.step.started"] = "plan.step.started"
    data: PlanStepStartedPayload


class PlanStepCompletedEvent(EventData):
    event: Literal["plan.step.completed"] = "plan.step.completed"
    data: PlanStepCompletedPayload


class PlanStepFailedEvent(EventData):
    event: Literal["plan.step.failed"] = "plan.step.failed"
    data: PlanStepFailedPayload


class PlanFailedEvent(EventData):
    event: Literal["plan.failed"] = "plan.failed"
    data: PlanFailedPayload


class PlanCancelledEvent(EventData):
    event: Literal["plan.cancelled"] = "plan.cancelled"
    data: PlanCancelledPayload


class SessionCancelledEvent(EventData):
    event: Literal["session.cancelled"] = "session.cancelled"
    data: SessionCancelledPayload


class SessionAwaitingInputEvent(EventData):
    event: Literal["session.awaiting_input"] = "session.awaiting_input"
    data: SessionAwaitingInputPayload


class SessionIterationLimitEvent(EventData):
    event: Literal["session.iteration_limit"] = "session.iteration_limit"
    data: SessionIterationLimitPayload


AnyEvent = Annotated[
    Union[
        TextDeltaEvent,
        ToolCallStartedEvent,
        ToolCallResultEvent,
        ApprovalRequestEvent,
        ApprovalResolvedEvent,
        SessionCompletedEvent,
        ErrorEvent,
        PlanCreatedEvent,
        PlanStepStartedEvent,
        PlanStepCompletedEvent,
        PlanStepFailedEvent,
        PlanFailedEvent,
        PlanCancelledEvent,
        SessionCancelledEvent,
        SessionAwaitingInputEvent,
        SessionIterationLimitEvent,
    ],
    Field(discriminator="event"),
]
