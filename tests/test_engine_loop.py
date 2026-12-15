"""The engine loop (core/engine/loop.py): when it runs tools, what it keeps in the
history, and when a cancel stops a turn. The LLM, tool listing and tool execution
are faked; the loop itself is real."""

import asyncio

import pytest

from config import get_settings
from core.engine import loop as loop_module
from core.engine import meta_tools
from core.session import Session
from models.events import ToolCallResultEvent
from models.messages import Role


def call(name="do_thing", call_id="call-1"):
    return {"id": call_id, "name": name, "arguments": "{}"}


TEXT = ("done", [], "stop")


class FakeLLM:
    def __init__(self, settings=None):
        self.script: list[tuple] = []
        self.calls = 0

    async def stream_llm(self, session, tools):
        self.calls += 1
        return self.script.pop(0)


class FakeSessions:
    def __init__(self):
        self.saved = []
        self.states: list[str] = []

    async def add_message(self, session_id, message):
        self.saved.append(message)

    async def set_state(self, session_id, state):
        self.states.append(state)


class FakeStore:
    def __init__(self):
        self.sessions = FakeSessions()


@pytest.fixture
def engine(monkeypatch):
    monkeypatch.setattr(get_settings(), "MAX_ITERATIONS", 10)
    monkeypatch.setattr(loop_module, "Agent", FakeLLM)

    async def no_tools(*args, **kwargs):
        return [], {}

    monkeypatch.setattr(loop_module.mcp_client, "list_tools", no_tools)
    return loop_module.Engine(get_settings())


class ToolsRun(list):
    """Names of the tools handle_tool was asked to run; `on_call` runs inside each call."""
    on_call = None


@pytest.fixture
def tools_run(monkeypatch):
    ran = ToolsRun()

    async def fake_handle_tool(session, tool_call_buffer, *args, **kwargs):
        ran.append(tool_call_buffer["name"])
        if ran.on_call:
            ran.on_call(session)
        return False

    monkeypatch.setattr(loop_module, "handle_tool", fake_handle_tool)
    return ran


def run(engine, session, store, *script):
    engine.llm.script = list(script)
    asyncio.run(engine.run(session, "hi", store))


def test_tool_calls_run_even_when_the_provider_reports_stop(engine, tools_run):
    session, store = Session("s1"), FakeStore()

    run(engine, session, store, ("", [call()], "stop"), TEXT)

    assert tools_run == ["do_thing"]
    assert engine.llm.calls == 2
    assert store.sessions.states[-1] == "completed"


def test_text_streamed_before_tool_calls_goes_with_the_first_call(engine, tools_run, monkeypatch):
    session, store = Session("s1"), FakeStore()
    contents = []

    async def fake_handle_tool(session, tool_call_buffer, *args, content=None, **kwargs):
        contents.append(content)
        return False

    monkeypatch.setattr(loop_module, "handle_tool", fake_handle_tool)

    run(engine, session, store, ("Let me check.", [call("a", "c1"), call("b", "c2")], "tool_calls"), TEXT)

    assert contents == ["Let me check.", None]
    # No separate text message: two assistant messages in a row are refused by strict providers.
    assert [(m.role, m.content) for m in store.sessions.saved] == [(Role.user, "hi"), (Role.assistant, "done")]


def test_no_empty_message_is_stored_when_tool_calls_come_without_text(engine, tools_run):
    session, store = Session("s1"), FakeStore()

    run(engine, session, store, ("", [call()], "tool_calls"), TEXT)

    assert [(m.role, m.content) for m in store.sessions.saved] == [(Role.user, "hi"), (Role.assistant, "done")]


def test_a_cancel_left_from_a_finished_turn_does_not_stop_the_next_one(engine, tools_run):
    session, store = Session("s1"), FakeStore()
    session.cancel_requested = True  # arrived after the previous turn had ended

    run(engine, session, store, ("", [call()], "tool_calls"), TEXT)

    assert tools_run == ["do_thing"]
    assert store.sessions.states[-1] == "completed"


def test_cancel_after_a_tool_call_stops_the_turn(engine, tools_run):
    session, store = Session("s1"), FakeStore()
    tools_run.on_call = lambda s: setattr(s, "cancel_requested", True)

    run(engine, session, store, ("", [call("first", "c1"), call("second", "c2")], "tool_calls"), TEXT)

    assert tools_run == ["first"]
    assert engine.llm.calls == 1
    assert store.sessions.states[-1] == "cancelled"
    assert session.cancel_requested is False


def test_cancel_during_meta_tool_calls_stops_before_the_next_llm_call(engine, tools_run, monkeypatch):
    session, store = Session("s1"), FakeStore()

    async def meta_handle(session, *args, **kwargs):
        session.cancel_requested = True
        return False

    monkeypatch.setattr(meta_tools, "handle", meta_handle)

    run(engine, session, store, ("", [call("create_plan")], "tool_calls"), TEXT)

    assert engine.llm.calls == 1
    assert tools_run == []
    assert store.sessions.states[-1] == "cancelled"


@pytest.mark.parametrize("arguments", ['{"amount": 5', "[1, 2]", "not json"])
def test_invalid_arguments_become_a_tool_error_the_model_can_correct(engine, tools_run, arguments):
    session, store = Session("s1"), FakeStore()
    budget = session.failure_budget
    bad = {"id": "c1", "name": "pay", "arguments": arguments}

    run(engine, session, store, ("Paying.", [bad], "tool_calls"), TEXT)

    assert tools_run == []  # never sent to a tool server
    assert engine.llm.calls == 2  # the turn went on
    assert store.sessions.states[-1] == "completed"
    assert session.failure_budget == budget - 1
    assistant, result, final = store.sessions.saved[1:]
    assert assistant.content == "Paying."
    assert assistant.tool_calls[0]["function"]["arguments"] == "{}"
    assert result.role == Role.tool and result.tool_call_id == "c1"
    assert "not a valid JSON object" in result.content
    assert final.content == "done"
    assert [e.data.call_id for e in session._event_log if isinstance(e, ToolCallResultEvent)] == ["c1"]
