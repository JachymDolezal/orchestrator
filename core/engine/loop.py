"""Main agentic loop — drives one full user turn from message to completion."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from core.engine.llm import stream_llm
from core.engine.tools import handle_tool
from core.mcp import client as mcp_client
from core.session import Session
from models.events import ErrorEvent, ErrorPayload, SessionCompletedEvent, SessionCompletedPayload
from models.messages import ModelMessage, Role

if TYPE_CHECKING:
    from core.store import InMemorySessionStore, PostgresSessionStore
    SessionStore = InMemorySessionStore | PostgresSessionStore

MAX_ITERATIONS = 10


async def run(session: Session, user_message: str, store) -> None:
    """
    Entry point called by the route handler.
    Appends the user message, runs the LLM loop, and emits SSE events throughout.
    """
    try:
        msg = ModelMessage(role=Role.user, content=user_message)
        await store.add_message(session.session_id, msg)

        tools, risk_map = await mcp_client.list_tools()

        for _ in range(MAX_ITERATIONS):
            text_buffer, tool_call_buffer, finish_reason = await stream_llm(session, tools)

            if finish_reason == "tool_calls" and tool_call_buffer:
                await handle_tool(session, tool_call_buffer, risk_map, store)
            else:
                if text_buffer:
                    final_msg = ModelMessage(role=Role.assistant, content=text_buffer)
                    await store.add_message(session.session_id, final_msg)
                await store.set_state(session.session_id, "completed")
                await session.emit(SessionCompletedEvent(data=SessionCompletedPayload()))
                return

        await store.set_state(session.session_id, "completed")
        await session.emit(
            SessionCompletedEvent(data=SessionCompletedPayload(message="Max iterations reached."))
        )

    except asyncio.CancelledError:
        raise
    except Exception as e:
        await store.set_state(session.session_id, "error")
        await session.emit(ErrorEvent(data=ErrorPayload(message=str(e))))
    finally:
        if session.approval_future and not session.approval_future.done():
            session.approval_future.cancel()
