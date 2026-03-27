"""Tool execution — risk checking, approval gating, result recording."""

import asyncio
import json
import uuid

from core.mcp import client as mcp_client
from core.session import Session
from models.events import (
    ApprovalRequestEvent,
    ApprovalRequestPayload,
    ToolCallResultEvent,
    ToolCallResultPayload,
    ToolCallStartedEvent,
    ToolCallStartedPayload,
)
from models.messages import ModelMessage, Role, ToolCallInfo


async def handle_tool(
    session: Session,
    tool_call_buffer: dict,
    risk_map: dict[str, str],
) -> None:
    """Route a tool call to auto-execution or approval based on its risk level."""
    call_id = tool_call_buffer["id"]
    tool_name = tool_call_buffer["name"]
    tool_args = json.loads(tool_call_buffer["arguments"] or "{}")
    risk = risk_map.get(tool_name, "medium")

    # Record the assistant's tool-call request in message history
    session.messages.append(ModelMessage(
        role=Role.assistant,
        tool_calls=[{
            "id": call_id,
            "type": "function",
            "function": {"name": tool_name, "arguments": json.dumps(tool_args)},
        }],
    ))

    await session.emit(ToolCallStartedEvent(data=ToolCallStartedPayload(
        call_id=call_id,
        tool=tool_name,
        args=tool_args,
    )))

    if risk == "low":
        result = await mcp_client.call_tool(tool_name, tool_args)
    else:
        result = await _request_approval(session, call_id, tool_name, tool_args, risk)

    await _record_tool_result(session, call_id, tool_name, result)


async def _request_approval(
    session: Session,
    call_id: str,
    tool_name: str,
    tool_args: dict,
    risk: str,
) -> str:
    """Pause the engine, emit an approval request, and wait for POST /confirm."""
    session.pending_tool_call = ToolCallInfo(call_id=call_id, tool=tool_name, args=tool_args)
    session.approval_future = asyncio.get_event_loop().create_future()
    session.set_state("awaiting_user_confirmation")

    await session.emit(ApprovalRequestEvent(data=ApprovalRequestPayload(
        request_id=str(uuid.uuid4()),
        tool=tool_name,
        risk=risk,
    )))

    outcome: dict = await session.approval_future  # suspends until POST /confirm

    session.approval_future = None
    session.pending_tool_call = None
    session.set_state("active")

    if outcome["approved"]:
        # Use patched args from the confirm body if provided, otherwise original args
        args = outcome["args"] if outcome.get("args") is not None else tool_args
        return await mcp_client.call_tool(tool_name, args)
    else:
        return f"Tool '{tool_name}' was rejected by the user."


async def _record_tool_result(
    session: Session,
    call_id: str,
    tool_name: str,
    result: str,
) -> None:
    await session.emit(ToolCallResultEvent(data=ToolCallResultPayload(
        call_id=call_id,
        tool=tool_name,
        result=result,
    )))
    session.messages.append(ModelMessage(
        role=Role.tool,
        content=result,
        tool_call_id=call_id,
    ))
