"""
Internal meta-tools — handled by the engine, never forwarded to MCP.

The LLM can call these alongside regular MCP tools:

  create_plan   — declare a multi-step plan before execution begins
  start_step    — advance to the next step (auto-completes the previous one)
  ask_user      — pause and request clarification from the user
"""

import json
import uuid

from core.session import Session, SessionState
from models.events import (
    PlanCreatedEvent,
    PlanCreatedPayload,
    PlanStepCompletedEvent,
    PlanStepCompletedPayload,
    PlanStepStartedEvent,
    PlanStepStartedPayload,
    SessionAwaitingInputEvent,
    SessionAwaitingInputPayload,
    TextDeltaEvent,
    TextDeltaPayload,
    ToolCallResultEvent,
    ToolCallResultPayload,
    ToolCallStartedEvent,
    ToolCallStartedPayload,
)
from models.messages import ModelMessage, Role
from models.plan import Plan, PlanStep

# Names the loop checks before dispatching to MCP
META_TOOL_NAMES: frozenset[str] = frozenset({"create_plan", "start_step", "ask_user"})

META_TOOL_SCHEMAS: list[dict] = [
    {
        "type": "function",
        "function": {
            "name": "create_plan",
            "description": (
                "Create a structured execution plan before tackling a multi-step task. "
                "Call this when the request requires more than one distinct action. "
                "Define the overall goal and an ordered list of steps. "
                "Then work through the steps using available tools, calling start_step "
                "before the tool calls for each step."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "goal": {
                        "type": "string",
                        "description": "Short description of the overall objective.",
                    },
                    "steps": {
                        "type": "array",
                        "description": "Ordered steps to complete the goal.",
                        "items": {
                            "type": "object",
                            "properties": {
                                "id": {
                                    "type": "string",
                                    "description": "Short slug, e.g. 'fetch-invoices'.",
                                },
                                "description": {
                                    "type": "string",
                                    "description": "Human-readable description of this step.",
                                },
                            },
                            "required": ["id", "description"],
                        },
                    },
                },
                "required": ["goal", "steps"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "start_step",
            "description": (
                "Mark the beginning of a plan step. Call this before executing the "
                "tool(s) for that step. The previous running step, if any, is "
                "automatically marked complete."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "step_id": {
                        "type": "string",
                        "description": "The id of the step you are about to start.",
                    },
                },
                "required": ["step_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "ask_user",
            "description": (
                "Pause execution and ask the user a clarifying question. "
                "Use this when you need more information to proceed correctly. "
                "The session will wait for the user's reply before continuing."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "question": {
                        "type": "string",
                        "description": "The question to ask the user.",
                    },
                },
                "required": ["question"],
            },
        },
    },
]

#todo I dont like this meta tool calling it should be handled differently
async def handle(
    session: Session,
    store,
    call_id: str,
    tool_name: str,
    tool_args: dict,
    content: str | None = None,
) -> bool:
    """
    Handle a meta-tool call. Records messages and emits events exactly like a
    regular tool call so the conversation history stays consistent.

    Returns True if the loop should stop after this call (ask_user case).
    """
    if tool_name == "ask_user":
        return await _ask_user(session, store, call_id, tool_args, content)

    assistant_msg = ModelMessage(
        role=Role.assistant,
        content=content,
        tool_calls=[{
            "id": call_id,
            "type": "function",
            "function": {"name": tool_name, "arguments": json.dumps(tool_args)},
        }],
    )
    session.messages.append(assistant_msg)
    await store.sessions.add_message(session.session_id, assistant_msg)

    await session.emit(ToolCallStartedEvent(data=ToolCallStartedPayload(
        call_id=call_id, tool=tool_name, args=tool_args,
    )))

    if tool_name == "create_plan":
        result, stop = await _create_plan(session, tool_args)
    elif tool_name == "start_step":
        result, stop = await _start_step(session, tool_args)
    else:
        result, stop = f"Unknown meta-tool: {tool_name}", False

    tool_msg = ModelMessage(role=Role.tool, content=result, tool_call_id=call_id)
    session.messages.append(tool_msg)
    await store.sessions.add_message(session.session_id, tool_msg)

    await session.emit(ToolCallResultEvent(data=ToolCallResultPayload(
        call_id=call_id, tool=tool_name, result=result,
    )))

    return stop


async def _create_plan(session: Session, args: dict) -> tuple[str, bool]:
    goal = args.get("goal", "")
    raw_steps = args.get("steps", [])
    steps = [PlanStep(id=s["id"], description=s["description"]) for s in raw_steps]
    plan = Plan(id=str(uuid.uuid4()), goal=goal, steps=steps)
    session.plan = plan

    await session.emit(PlanCreatedEvent(data=PlanCreatedPayload(
        plan_id=plan.id,
        goal=goal,
        steps=[{"id": s.id, "description": s.description} for s in steps],
    )))
    return f"Plan created with {len(steps)} step(s). Proceed with start_step.", False


async def _start_step(session: Session, args: dict) -> tuple[str, bool]:
    step_id = args.get("step_id", "")
    if session.plan is None:
        return "No active plan. Call create_plan first.", False

    # Capture the currently running step before advancing so we can emit completed
    previously_running = session.plan.current_step()

    step = session.plan.start_step(step_id)
    if step is None:
        return f"Step '{step_id}' not found in plan.", False

    if previously_running:
        await session.emit(PlanStepCompletedEvent(data=PlanStepCompletedPayload(
            plan_id=session.plan.id,
            step_id=previously_running.id,
        )))

    await session.emit(PlanStepStartedEvent(data=PlanStepStartedPayload(
        plan_id=session.plan.id,
        step_id=step.id,
        description=step.description,
    )))
    return f"Step '{step_id}' started.", False


async def _ask_user(session: Session, store, call_id: str, args: dict, content: str | None = None) -> bool:
    """The question is shown as the assistant's text, not as a tool call:
    it is how the model talks to the user. `content` is text streamed before it."""
    question = args.get("question", "")
    shown = f"\n\n{question}" if content else question
    assistant_msg = ModelMessage(
        role=Role.assistant,
        content=(content or "") + shown,
        tool_calls=[{
            "id": call_id,
            "type": "function",
            "function": {"name": "ask_user", "arguments": json.dumps(args)},
        }],
    )
    tool_msg = ModelMessage(role=Role.tool, content="Waiting for user response.", tool_call_id=call_id)
    for msg in (assistant_msg, tool_msg):
        session.messages.append(msg)
        await store.sessions.add_message(session.session_id, msg)

    await session.emit(TextDeltaEvent(data=TextDeltaPayload(text=shown)))
    session.set_state(SessionState.awaiting_input)
    await session.emit(SessionAwaitingInputEvent(data=SessionAwaitingInputPayload(
        question=question,
    )))
    return True
