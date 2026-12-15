"""One LLM turn (core/engine/llm.py) and the provider call (core/providers/requesty.py):
which model is asked, and how a streamed reply is put together."""

import asyncio
from types import SimpleNamespace as NS

from config import get_settings
from core.engine.llm import Agent
from core.providers.requesty import RequestyProvider
from core.session import Session


def chunk(content=None, tool_calls=None, finish_reason=None):
    delta = NS(content=content, tool_calls=tool_calls)
    return NS(choices=[NS(delta=delta, finish_reason=finish_reason)])


def tool_delta(index, id=None, name=None, arguments=None):
    return NS(index=index, id=id, function=NS(name=name, arguments=arguments))


class FakeProvider:
    def __init__(self, chunks):
        self.chunks = chunks
        self.models = []

    async def acompletion(self, messages, tools, model=None):
        self.models.append(model)

        async def stream():
            for c in self.chunks:
                yield c
        return stream()


def stream(chunks, model=None):
    agent = Agent(get_settings())
    agent.llm_provider = FakeProvider(chunks)
    session = Session("s1")
    session.model = model
    result = asyncio.run(agent.stream_llm(session, []))
    return result, agent.llm_provider, session


def test_the_agents_model_is_sent_to_the_provider():
    _, provider, _ = stream([chunk("hi", finish_reason="stop")], model="agent-model")
    assert provider.models == ["agent-model"]


def test_without_an_agent_model_the_configured_one_is_sent():
    _, provider, _ = stream([chunk("hi", finish_reason="stop")])
    assert provider.models == [get_settings().LLM_MODEL]


def test_the_provider_uses_the_model_it_is_given(monkeypatch):
    provider = RequestyProvider(get_settings())
    sent = {}

    async def create(**kwargs):
        sent.update(kwargs)
        return "stream"

    provider.client = NS(chat=NS(completions=NS(create=create)))

    asyncio.run(provider.acompletion([], [], "agent-model"))
    assert sent["model"] == "agent-model"
    asyncio.run(provider.acompletion([], []))
    assert sent["model"] == get_settings().LLM_MODEL


def test_chunks_without_choices_are_skipped():
    usage_only = NS(choices=[])
    (text, calls, finish), _, _ = stream([chunk("Hel"), chunk("lo", finish_reason="stop"), usage_only])
    assert (text, calls, finish) == ("Hello", [], "stop")


def test_text_is_streamed_to_the_client_as_it_arrives():
    _, _, session = stream([chunk("Hel"), chunk("lo", finish_reason="stop")])
    assert [e.data.text for e in session._event_log if e.event == "text_delta"] == ["Hel", "lo"]


def test_parallel_tool_calls_are_assembled_by_index():
    chunks = [
        chunk(tool_calls=[tool_delta(0, id="a", name="list_", arguments='{"x"')]),
        chunk(tool_calls=[tool_delta(1, id="b", name="get_thing", arguments="{}")]),
        chunk(tool_calls=[tool_delta(0, name="invoices", arguments=": 1}")], finish_reason="tool_calls"),
    ]
    (text, calls, finish), _, _ = stream(chunks)
    assert text == "" and finish == "tool_calls"
    assert calls == [
        {"id": "a", "name": "list_invoices", "arguments": '{"x": 1}'},
        {"id": "b", "name": "get_thing", "arguments": "{}"},
    ]


def test_a_call_without_an_id_gets_one():
    chunks = [
        chunk(tool_calls=[tool_delta(0, name="a", arguments="{}")]),
        chunk(tool_calls=[tool_delta(1, name="b", arguments="{}")], finish_reason="tool_calls"),
    ]
    (_, calls, _), _, _ = stream(chunks)
    ids = [c["id"] for c in calls]
    assert all(i.startswith("call_") for i in ids) and len(set(ids)) == 2


def test_calls_without_an_index_are_kept_apart_by_their_id():
    chunks = [
        chunk(tool_calls=[tool_delta(None, id="a", name="first", arguments='{"x": 1}')]),
        chunk(tool_calls=[tool_delta(None, id="b", name="second", arguments="{}")], finish_reason="tool_calls"),
    ]
    (_, calls, _), _, _ = stream(chunks)
    assert calls == [
        {"id": "a", "name": "first", "arguments": '{"x": 1}'},
        {"id": "b", "name": "second", "arguments": "{}"},
    ]


def test_a_call_streamed_without_an_index_is_put_together():
    chunks = [
        chunk(tool_calls=[tool_delta(None, id="a", name="get", arguments='{"x"')]),
        chunk(tool_calls=[tool_delta(None, arguments=": 1}")], finish_reason="tool_calls"),
    ]
    (_, calls, _), _, _ = stream(chunks)
    assert calls == [{"id": "a", "name": "get", "arguments": '{"x": 1}'}]
