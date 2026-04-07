"""Main agentic loop — drives one full user turn from message to completion."""

import asyncio

from core.engine.llm import stream_llm
from core.engine.tools import handle_tool
from core.mcp import client as mcp_client
from core.session import Session
from models.events import ErrorEvent, ErrorPayload, SessionCompletedEvent, SessionCompletedPayload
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
        tools, risk_map = await mcp_client.list_tools()

        for _ in range(MAX_ITERATIONS):
            text_buffer, tool_call_buffer, finish_reason = await stream_llm(session, tools)

            if finish_reason == "tool_calls" and tool_call_buffer:
                await handle_tool(session, tool_call_buffer, risk_map, store)
            else:
                if text_buffer:
                    final_msg = ModelMessage(role=Role.assistant, content=text_buffer)
                    session.messages.append(final_msg)
                    await store.add_message(session.session_id, final_msg)
                await store.set_state(session.session_id, "completed")
                session.set_state("completed")
                await session.emit(SessionCompletedEvent(data=SessionCompletedPayload()))
                return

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
