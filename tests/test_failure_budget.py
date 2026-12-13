"""Failure budget tests for the engine loop (core/engine/loop.py).

Spec under test:
  - FAILURE_BUDGET consecutive tool failures exhaust the budget → summary request, session "failed"
  - a successful tool call resets the budget, so non-consecutive failures never exhaust it
  - meta-tool calls (create_plan / start_step / ask_user) do not reset the budget
  - the budget carries across turns: only a successful tool call resets it (current behavior)

The LLM, MCP tool listing and tool execution are faked; the loop itself is real.

Run from the repo root:
    uv run --with pytest python -m pytest tests -v
"""

import os

os.environ.setdefault("LLM_API_KEY", "test")

import asyncio

import pytest

from config import get_settings
from core.engine import loop as loop_module
from core.engine import meta_tools
from core.session import Session

BUDGET = 3

FAIL = "fail"
OK = "ok"


def tool_call(name="do_thing", call_id="call"):
    return {"id": call_id, "name": name, "arguments": "{}"}


def tool_turn(name="do_thing"):
    """One LLM response that calls a single tool."""
    return ("", [tool_call(name)], "tool_calls")


TEXT_TURN = ("done", [], "stop")


class FakeLLM:
    """Replays scripted LLM responses. A call with no tools is the budget-exhausted summary request."""

    def __init__(self, settings=None):
        self.script: list[tuple] = []
        self.summary_requests = 0

    async def stream_llm(self, session, tools):
        if not tools:
            self.summary_requests += 1
            return ("summary", [], "stop")
        return self.script.pop(0)


class FakeSessions:
    def __init__(self):
        self.states: list[str] = []

    async def add_message(self, session_id, message):
        pass

    async def set_state(self, session_id, state):
        self.states.append(state)


class FakeStore:
    def __init__(self):
        self.sessions = FakeSessions()


@pytest.fixture
def engine(monkeypatch):
    monkeypatch.setattr(get_settings(), "FAILURE_BUDGET", BUDGET)
    monkeypatch.setattr(get_settings(), "MAX_ITERATIONS", 20)
    monkeypatch.setattr(loop_module, "Agent", FakeLLM)

    async def fake_list_tools(*args, **kwargs):
        return [], {}

    monkeypatch.setattr(loop_module.mcp_client, "list_tools", fake_list_tools)

    async def fake_meta_handle(*args, **kwargs):
        return False

    monkeypatch.setattr(meta_tools, "handle", fake_meta_handle)
    return loop_module.Engine(get_settings())


@pytest.fixture
def tool_outcomes(monkeypatch):
    """Queue of handle_tool results; FAIL → is_error=True, OK → is_error=False."""
    outcomes: list[str] = []
    calls: list[str] = []

    async def fake_handle_tool(session, tool_call_buffer, *args, **kwargs):
        calls.append(tool_call_buffer["name"])
        return outcomes.pop(0) == FAIL

    monkeypatch.setattr(loop_module, "handle_tool", fake_handle_tool)
    return outcomes, calls


def new_session() -> Session:
    session = Session("s1")
    session.failure_budget = BUDGET
    return session


def run_turn(engine, session, store, script):
    engine.llm.script = list(script)
    asyncio.run(engine.run(session, "hi", store))


def test_consecutive_failures_exhaust_budget(engine, tool_outcomes):
    outcomes, calls = tool_outcomes
    outcomes += [FAIL] * BUDGET
    session, store = new_session(), FakeStore()

    run_turn(engine, session, store, [tool_turn()] * BUDGET)

    assert len(calls) == BUDGET
    assert engine.llm.summary_requests == 1
    assert store.sessions.states[-1] == "failed"
    assert session.state == "failed"


def test_success_resets_budget(engine, tool_outcomes):
    outcomes, _ = tool_outcomes
    # BUDGET failures in total, but never BUDGET in a row
    outcomes += [FAIL, FAIL, OK, FAIL, FAIL]
    session, store = new_session(), FakeStore()

    run_turn(engine, session, store, [tool_turn()] * 5 + [TEXT_TURN])

    assert engine.llm.summary_requests == 0
    assert store.sessions.states[-1] == "completed"
    assert session.failure_budget == BUDGET - 2


def test_meta_tool_does_not_reset_budget(engine, tool_outcomes):
    outcomes, calls = tool_outcomes
    outcomes += [FAIL] * BUDGET
    session, store = new_session(), FakeStore()

    script = [tool_turn(), tool_turn(), tool_turn("start_step"), tool_turn()]
    run_turn(engine, session, store, script)

    assert calls == ["do_thing"] * BUDGET
    assert engine.llm.summary_requests == 1
    assert store.sessions.states[-1] == "failed"


def test_budget_exhausts_within_one_llm_response(engine, tool_outcomes):
    outcomes, calls = tool_outcomes
    outcomes += [FAIL] * (BUDGET + 1)
    session, store = new_session(), FakeStore()

    parallel = ("", [tool_call(call_id=f"c{i}") for i in range(BUDGET + 1)], "tool_calls")
    run_turn(engine, session, store, [parallel])

    # remaining calls in the same response are not executed once the budget is gone
    assert len(calls) == BUDGET
    assert store.sessions.states[-1] == "failed"


def test_budget_carries_across_turns(engine, tool_outcomes):
    """Documents current behavior: a new user turn does not reset the budget."""
    outcomes, _ = tool_outcomes
    outcomes += [FAIL] * BUDGET
    session, store = new_session(), FakeStore()

    run_turn(engine, session, store, [tool_turn()] * (BUDGET - 1) + [TEXT_TURN])
    assert store.sessions.states[-1] == "completed"
    assert session.failure_budget == 1

    run_turn(engine, session, store, [tool_turn()])
    assert engine.llm.summary_requests == 1
    assert store.sessions.states[-1] == "failed"
