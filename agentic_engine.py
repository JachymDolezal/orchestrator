import asyncio
import json
import uuid
import litellm
litellm._turn_on_debug()

from config import Settings
from models import (
    ModelMessage, Role, ToolCallInfo,
    TextDeltaEvent, TextDeltaPayload,
    ToolCallStartedEvent, ToolCallStartedPayload,
    ToolCallResultEvent, ToolCallResultPayload,
    ApprovalRequestEvent, ApprovalRequestPayload,
    SessionCompletedEvent, SessionCompletedPayload,
    ErrorEvent, ErrorPayload,
)
from session import Session
import mcp_client

settings = Settings()
MAX_ITERATIONS = 10


async def run(session: Session, user_message: str) -> None:
    try:
        session.messages.append(ModelMessage(role=Role.user, content=user_message))

        tools, risk_map = await mcp_client.list_tools()

        for _ in range(MAX_ITERATIONS):
            text_buffer, tool_call_buffer, finish_reason = await _stream_llm(session, tools)

            if finish_reason == "tool_calls" and tool_call_buffer:
                await _handle_tool(session, tool_call_buffer, risk_map)
            else:
                # Final text response — loop complete
                if text_buffer:
                    session.messages.append(ModelMessage(role=Role.assistant, content=text_buffer))
                session.set_state("completed")
                await session.emit(SessionCompletedEvent(data=SessionCompletedPayload()))
                return

        # Max iterations reached
        session.set_state("completed")
        await session.emit(SessionCompletedEvent(data=SessionCompletedPayload(message="Max iterations reached.")))

    except asyncio.CancelledError:
        raise
    except Exception as e:
        session.set_state("error")
        await session.emit(ErrorEvent(data=ErrorPayload(message=str(e))))
    finally:
        if session.approval_future and not session.approval_future.done():
            session.approval_future.cancel()


async def _stream_llm(
    session: Session,
    tools: list[dict],
) -> tuple[str, dict | None, str | None]:
    """Stream one LLM turn. Returns (text_buffer, tool_call_buffer, finish_reason)."""
    messages = [m.to_llm_dict() for m in session.messages]

    kwargs: dict = dict(
        model=settings.LITELLM_MODEL,
        api_key=settings.LITELLM_API_KEY,
        messages=messages,
        tools=tools or None,
        stream=True,
    )
    if settings.LITELLM_BASE_URL:
        kwargs["api_base"] = settings.LITELLM_BASE_URL

    response = await litellm.acompletion(**kwargs)

    text_buffer = ""
    tool_call_buffer: dict | None = None
    finish_reason: str | None = None

    async for chunk in response:
        choice = chunk.choices[0]
        delta = choice.delta

        if choice.finish_reason:
            finish_reason = choice.finish_reason

        if delta.content:
            text_buffer += delta.content
            await session.emit(TextDeltaEvent(data=TextDeltaPayload(text=delta.content)))

        if delta.tool_calls:
            tc = delta.tool_calls[0]
            if tool_call_buffer is None:
                tool_call_buffer = {"id": "", "name": "", "arguments": ""}
            if tc.id:
                tool_call_buffer["id"] = tc.id
            if tc.function:
                if tc.function.name:
                    tool_call_buffer["name"] += tc.function.name
                if tc.function.arguments:
                    tool_call_buffer["arguments"] += tc.function.arguments

    return text_buffer, tool_call_buffer, finish_reason


async def _handle_tool(session: Session, tool_call_buffer: dict, risk_map: dict) -> None:
    call_id = tool_call_buffer["id"]
    tool_name = tool_call_buffer["name"]
    tool_args = json.loads(tool_call_buffer["arguments"] or "{}")
    risk = risk_map.get(tool_name, "medium")  # default to medium if unknown

    # Record the assistant's tool call in history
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
    """Pause the engine, emit an approval request, wait for POST /confirm."""
    session.pending_tool_call = ToolCallInfo(call_id=call_id, tool=tool_name, args=tool_args)
    session.approval_future = asyncio.Future()
    session.set_state("awaiting_user_confirmation")

    await session.emit(ApprovalRequestEvent(data=ApprovalRequestPayload(
        request_id=str(uuid.uuid4()),
        tool=tool_name,
        risk=risk,
    )))

    outcome: dict = await session.approval_future  # suspended until POST /confirm

    session.approval_future = None
    session.pending_tool_call = None
    session.set_state("active")

    if outcome["approved"]:
        args = outcome.get("args", tool_args)  # allow patched args from confirm body
        return await mcp_client.call_tool(tool_name, args)
    else:
        return f"Tool '{tool_name}' was rejected by the user."


async def _record_tool_result(session: Session, call_id: str, tool_name: str, result: str) -> None:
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
