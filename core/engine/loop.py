"""Main agentic loop — drives one full user turn from message to completion."""

import asyncio
import json

from core.engine import meta_tools
from core.engine.llm import stream_llm
from core.engine.tools import handle_tool
from core.mcp import client as mcp_client
from core.session import Session
from models.events import (
    ErrorEvent,
    ErrorPayload,
    PlanCancelledEvent,
    PlanCancelledPayload,
    PlanFailedEvent,
    PlanFailedPayload,
    PlanStepFailedEvent,
    PlanStepFailedPayload,
    SessionCancelledEvent,
    SessionCancelledPayload,
    SessionCompletedEvent,
    SessionCompletedPayload,
)
from models.messages import ModelMessage, Role

MAX_ITERATIONS = 10


async def run(session: Session, user_message: str, store) -> None:
    """Entry point: append user message then run the LLM loop."""
    msg = ModelMessage(role=Role.user, content=user_message)
    session.messages.append(msg)
    await store.add_message(session.session_id, msg)
    await _loop(session, store)


async def resume(session: Session, store) -> None:
    """
    Re-enter the loop after a server restart with a resolved escalation.
    The tool result was already injected into session.messages and the DB
    by the /approvals/{id}/respond route before calling this.
    """
    await _loop(session, store)


async def _loop(session: Session, store) -> None:
    """Core LLM loop shared by run() and resume()."""
    try:
        tools, risk_map = await mcp_client.list_tools(session.mcp_servers)
        all_tools = meta_tools.META_TOOL_SCHEMAS + tools

        for _ in range(MAX_ITERATIONS):
            text_buffer, tool_call_list, finish_reason = await stream_llm(session, all_tools)

            if finish_reason == "tool_calls" and tool_call_list:
                for tool_call_buffer in tool_call_list:
                    call_id = tool_call_buffer["id"]
                    tool_name = tool_call_buffer["name"]
                    tool_args = json.loads(tool_call_buffer.get("arguments") or "{}")

                    if tool_name in meta_tools.META_TOOL_NAMES:
                        stop = await meta_tools.handle(session, store, call_id, tool_name, tool_args)
                        if stop:
                            # ask_user — persist state and wait for next message
                            await store.set_state(session.session_id, "awaiting_input")
                            return
                    else:
                        is_error = await handle_tool(session, tool_call_buffer, risk_map, store, session.mcp_servers)

                        if is_error:
                            if session.plan:
                                failed_step = session.plan.fail_current()
                                if failed_step:
                                    await session.emit(PlanStepFailedEvent(data=PlanStepFailedPayload(
                                        plan_id=session.plan.id,
                                        step_id=failed_step.id,
                                        reason="Tool execution failed.",
                                    )))
                            session.failure_budget -= 1
                            if session.failure_budget <= 0:
                                await _exhaust_budget(session, store)
                                return

                        if session.cancel_requested:
                            await _cancel(session, store)
                            return

            else:
                # LLM produced text — normal completion
                if text_buffer:
                    final_msg = ModelMessage(role=Role.assistant, content=text_buffer)
                    session.messages.append(final_msg)
                    await store.add_message(session.session_id, final_msg)
                if session.plan:
                    session.plan.complete()
                await store.set_state(session.session_id, "completed")
                session.set_state("completed")
                await session.emit(SessionCompletedEvent(data=SessionCompletedPayload()))
                return

        # Max iterations reached — treat as normal completion
        if session.plan:
            session.plan.complete()
        await store.set_state(session.session_id, "completed")
        session.set_state("completed")
        await session.emit(
            SessionCompletedEvent(data=SessionCompletedPayload(message="Max iterations reached."))
        )

    except asyncio.CancelledError:
        raise
    except Exception as e:
        session.set_state("error")
        await store.set_state(session.session_id, "error")
        await session.emit(ErrorEvent(data=ErrorPayload(message=str(e))))
    finally:
        if session.approval_future and not session.approval_future.done():
            session.approval_future.cancel()


async def _exhaust_budget(session: Session, store) -> None:
    """
    Failure budget hit zero. Ask the LLM for a brief summary (no tools),
    then mark the session as failed.
    """
    if session.plan:
        session.plan.status = "failed"

    # Inject a system-style prompt so the LLM summarises without calling more tools
    summary_request = ModelMessage(
        role=Role.user,
        content=(
            "You have reached the maximum number of consecutive tool failures. "
            "Do not call any more tools. Write a brief summary: which steps succeeded, "
            "what failed and why, and what the user should try differently."
        ),
    )
    session.messages.append(summary_request)
    await store.add_message(session.session_id, summary_request)

    # One final LLM generation — no tools so it must produce text
    text_buffer, _, _ = await stream_llm(session, [])
    if text_buffer:
        summary_msg = ModelMessage(role=Role.assistant, content=text_buffer)
        session.messages.append(summary_msg)
        await store.add_message(session.session_id, summary_msg)

    if session.plan:
        await session.emit(PlanFailedEvent(data=PlanFailedPayload(
            plan_id=session.plan.id,
            message="Maximum failures reached.",
        )))

    await store.set_state(session.session_id, "failed")
    session.set_state("failed")
    # SessionCompletedEvent as the universal terminal signal for the SSE client
    await session.emit(SessionCompletedEvent(data=SessionCompletedPayload(message="Plan failed.")))


async def _cancel(session: Session, store) -> None:
    """Light cancellation: wait for the current tool to finish, then stop cleanly."""
    if session.plan:
        current = session.plan.current_step()
        if current:
            current.status = "skipped"
        session.plan.status = "cancelled"
        await session.emit(PlanCancelledEvent(data=PlanCancelledPayload(
            plan_id=session.plan.id,
        )))

    await store.set_state(session.session_id, "cancelled")
    session.set_state("cancelled")
    await session.emit(SessionCancelledEvent(data=SessionCancelledPayload()))
    await session.emit(SessionCompletedEvent(data=SessionCompletedPayload(message="Cancelled.")))
