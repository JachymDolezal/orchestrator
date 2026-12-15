"""Main agentic loop — drives one full user turn from message to completion."""

import asyncio
import json
import logging
import os

from core.engine import meta_tools

from config import Settings


log = logging.getLogger(__name__)
from core.engine.llm import Agent
from core.engine.tools import handle_tool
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
)
from models.messages import ModelMessage, Role
from models.plan import PlanStatus

#:TODO make this a normal service

class Engine:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.llm = Agent(settings)

    async def run(self, session: Session, user_message: str, store) -> None:
        """Entry point: append user message then run the LLM loop."""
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
                log.info("[%s] iteration %d — calling LLM", sid, iteration + 1)
                # TODO: find if we can have finish_reason enum based on the provider or something because it can be also a problem + its sus
                text_buffer, tool_call_list, finish_reason = await self.llm.stream_llm(session, all_tools)
                log.info("[%s] LLM done — finish_reason=%s tool_calls=%d", sid, finish_reason, len(tool_call_list))

                if finish_reason == "tool_calls" and tool_call_list:
                    for tool_call_buffer in tool_call_list:
                        call_id = tool_call_buffer["id"]
                        tool_name = tool_call_buffer["name"]
                        # todo handle exception
                        tool_args = json.loads(tool_call_buffer.get("arguments") or "{}")

                        if tool_name in meta_tools.META_TOOL_NAMES:
                            log.info("[%s] meta-tool %s", sid, tool_name)
                            stop = await meta_tools.handle(session, store, call_id, tool_name, tool_args)
                            if stop:
                                log.info("[%s] awaiting_input (ask_user)", sid)
                                #TODO this is weird thing that can cause some issues we might we need to debug this
                                await store.sessions.set_state(session.session_id, "awaiting_input")
                                return
                        else:
                            log.info("[%s] tool %s — dispatching", sid, tool_name)
                            # TODO: we might want to return the reason so we can log it and work with it better
                            is_error = await handle_tool(session, tool_call_buffer, risk_map, store, session.mcp_servers)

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
                                # TODO: check if failure budget counts for rejects etc.
                                session.failure_budget = self.settings.FAILURE_BUDGET

                            if session.cancel_requested:
                                log.info("[%s] cancel requested — stopping", sid)
                                await self._cancel(session, store)
                                return
                else:
                    # TODO: handle cancel in all cases of loop not only in tool calling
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
