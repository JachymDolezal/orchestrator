"""Main agentic loop — drives one full user turn from message to completion."""

import asyncio
import json
import logging
import os

from core.engine import meta_tools

from config import Settings


log = logging.getLogger(__name__)
from core.engine.llm import Agent
from core.engine.tools import _record_tool_result as record_tool_result, handle_tool
from core.logs import bind as bind_log_context
from core.mcp.client import mcp_client
from core.session import Session, SessionState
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
    SessionIterationLimitEvent,
    SessionIterationLimitPayload,
    ToolCallStartedEvent,
    ToolCallStartedPayload,
)
from models.messages import ModelMessage, Role
from models.plan import PlanStatus

#:TODO make this a normal service


def _parse_arguments(raw: str | None) -> dict | None:
    """The call's arguments, or None when the model sent something that is not a JSON object."""
    try:
        args = json.loads(raw or "{}")
    except ValueError:
        return None
    return args if isinstance(args, dict) else None


async def _record_bad_arguments(session: Session, store, tool_call_buffer: dict, content: str | None) -> None:
    """Answer the call with an error the model can correct, instead of ending the turn."""
    call_id, tool_name = tool_call_buffer["id"], tool_call_buffer["name"]
    # The history keeps "{}": some providers parse stored arguments and would refuse the raw text.
    assistant_msg = ModelMessage(role=Role.assistant, content=content, tool_calls=[{
        "id": call_id, "type": "function", "function": {"name": tool_name, "arguments": "{}"},
    }])
    session.messages.append(assistant_msg)
    await store.sessions.add_message(session.session_id, assistant_msg)
    await session.emit(ToolCallStartedEvent(data=ToolCallStartedPayload(call_id=call_id, tool=tool_name, args={})))
    raw = (tool_call_buffer.get("arguments") or "")[:200]
    await record_tool_result(
        session, call_id, tool_name,
        f"Tool '{tool_name}' was not called: its arguments were not a valid JSON object ({raw!r}). "
        f"Call it again with valid JSON arguments.",
        store,
    )

class Engine:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.llm = Agent(settings)

    async def run(self, session: Session, user_message: str, store) -> None:
        """Entry point: append user message then run the LLM loop."""
        # A cancel that arrived after the previous turn had already finished must not stop this one.
        session.cancel_requested = False
        msg = ModelMessage(role=Role.user, content=user_message)
        session.messages.append(msg)
        await store.sessions.add_message(session.session_id, msg)
        await self._loop(session, store)


    async def resume(self, session: Session, store) -> None:
        """
        Re-enter the loop after a server restart with a resolved escalation.
        The tool result was already injected into session.messages and the DB
        by the /approvals/{id}/respond route before calling this.
        """
        await self._loop(session, store)

    async def _cancel(self, session: Session, store) -> None:
        """Light cancellation: wait for the current tool to finish, then stop cleanly."""
        if session.plan:
            current = session.plan.current_step()
            if current:
                current.status = PlanStatus.skipped
            session.plan.status = PlanStatus.cancelled
            await session.emit(PlanCancelledEvent(data=PlanCancelledPayload(
                plan_id=session.plan.id,
            )))

        await store.sessions.set_state(session.session_id, "cancelled")
        session.set_state(SessionState.cancelled)
        await session.emit(SessionCancelledEvent(data=SessionCancelledPayload()))
        await session.emit(SessionCompletedEvent(data=SessionCompletedPayload(message="Cancelled.")))
        session.cancel_requested = False

    # todo refactor this loop to have less indentation and simplify some of the functionality
    async def _loop(self, session: Session, store) -> None:
        """Core LLM loop shared by run() and resume()."""
        sid = session.session_id
        # The turn runs for the session's owner, also when an admin posted the message.
        bind_log_context(user_id=session.user_id, session_id=sid)
        try:
            # TODO: this is not efficient think about some smart tool on demand or search based approaches
            tools, risk_map = await mcp_client.list_tools(session.mcp_servers, roles=session.roles, store=store)
            all_tools = meta_tools.META_TOOL_SCHEMAS + tools
            log.info("[%s] loop started — %d tools available", sid, len(all_tools))

            #TODO : have a proper context manager that will be able to jump into the engine, make it user friendly and efficient -> try to optimize token usage too
            for iteration in range(self.settings.MAX_ITERATIONS):
                if session.cancel_requested:
                    log.info("[%s] cancel requested — stopping", sid)
                    await self._cancel(session, store)
                    return
                log.info("[%s] iteration %d — calling LLM", sid, iteration + 1)
                text_buffer, tool_call_list, finish_reason = await self.llm.stream_llm(session, all_tools)
                log.info("[%s] LLM done — finish_reason=%s tool_calls=%d", sid, finish_reason, len(tool_call_list))

                # Not finish_reason: some providers report "stop" for a reply that calls tools.
                if tool_call_list:
                    # Text the user already saw streamed goes with the first call, so the history
                    # keeps it without two assistant messages in a row (strict providers reject that).
                    content = text_buffer or None
                    for tool_call_buffer in tool_call_list:
                        call_id = tool_call_buffer["id"]
                        tool_name = tool_call_buffer["name"]
                        tool_args = _parse_arguments(tool_call_buffer.get("arguments"))
                        counts_for_budget = True

                        if tool_args is None:
                            log.warning("[%s] tool %s — arguments are not a JSON object", sid, tool_name)
                            await _record_bad_arguments(session, store, tool_call_buffer, content)
                            is_error = True
                        elif tool_name in meta_tools.META_TOOL_NAMES:
                            log.info("[%s] meta-tool %s", sid, tool_name)
                            stop = await meta_tools.handle(session, store, call_id, tool_name, tool_args, content=content)
                            if stop:
                                log.info("[%s] awaiting_input (ask_user)", sid)
                                await store.sessions.set_state(session.session_id, "awaiting_input")
                                return
                            counts_for_budget = False
                        else:
                            log.info("[%s] tool %s — dispatching", sid, tool_name)
                            # TODO: we might want to return the reason so we can log it and work with it better
                            is_error = await handle_tool(session, tool_call_buffer, risk_map, store,
                                                         session.mcp_servers, content=content)
                        content = None

                        if counts_for_budget:
                            if is_error:
                                log.warning("[%s] tool %s failed — budget remaining: %d", sid, tool_name, session.failure_budget - 1)
                                if session.plan:
                                    failed_step = session.plan.fail_current()
                                    if failed_step:
                                        await session.emit(PlanStepFailedEvent(data=PlanStepFailedPayload(
                                            plan_id=session.plan.id,
                                            step_id=failed_step.id,
                                            reason="Tool execution failed.",
                                        )))
                                # TODO: delete this and have proper context manager
                                session.failure_budget -= 1
                                if session.failure_budget <= 0:
                                    log.warning("[%s] failure budget exhausted — requesting summary", sid)
                                    await self._exhaust_budget(session, store)
                                    return
                            else:
                                # A rejection, expiry or withdrawal is not a failure: a person decided.
                                session.failure_budget = self.settings.FAILURE_BUDGET

                        if session.cancel_requested:
                            log.info("[%s] cancel requested — stopping", sid)
                            await self._cancel(session, store)
                            return
                else:
                    # LLM produced text — normal completion
                    log.info("[%s] completed — text response, no tool calls", sid)
                    if text_buffer:
                        final_msg = ModelMessage(role=Role.assistant, content=text_buffer)
                        session.messages.append(final_msg)
                        await store.sessions.add_message(session.session_id, final_msg)
                    if session.plan:
                        session.plan.complete()
                    await store.sessions.set_state(session.session_id, "completed")
                    session.set_state(SessionState.completed)
                    await session.emit(SessionCompletedEvent(data=SessionCompletedPayload()))
                    return

            log.warning("[%s] max iterations (%d) reached", sid, self.settings.MAX_ITERATIONS)
            if session.plan:
                session.plan.complete()
            await store.sessions.set_state(session.session_id, "completed")
            session.set_state(SessionState.completed)
            await session.emit(SessionIterationLimitEvent(data=SessionIterationLimitPayload()))
            await session.emit(SessionCompletedEvent(data=SessionCompletedPayload()))

        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.exception("[%s] unhandled exception in loop: %s", sid, e)
            session.set_state(SessionState.error)
            await store.sessions.set_state(session.session_id, "error")
            await session.emit(ErrorEvent(data=ErrorPayload(message=str(e))))
        finally:
            session.approval_record_cancel()


    async def _exhaust_budget(self, session: Session, store) -> None:
        """
        Failure budget hit zero. Ask the LLM for a brief summary (no tools),
        then mark the session as failed.
        """
        if session.plan:
            session.plan.status = PlanStatus.failed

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
        await store.sessions.add_message(session.session_id, summary_request)

        # One final LLM generation — no tools so it must produce text
        text_buffer, _, _ = await self.llm.stream_llm(session, [])
        if text_buffer:
            summary_msg = ModelMessage(role=Role.assistant, content=text_buffer)
            session.messages.append(summary_msg)
            await store.sessions.add_message(session.session_id, summary_msg)

        if session.plan:
            await session.emit(PlanFailedEvent(data=PlanFailedPayload(
                plan_id=session.plan.id,
                message="Maximum failures reached.",
            )))

        await store.sessions.set_state(session.session_id, "failed")
        session.set_state(SessionState.failed)
        # SessionCompletedEvent as the universal terminal signal for the SSE client
        await session.emit(SessionCompletedEvent(data=SessionCompletedPayload(message="Plan failed.")))
