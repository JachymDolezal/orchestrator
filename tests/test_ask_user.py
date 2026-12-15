"""ask_user shows its question as the assistant's text and ends the stream with
awaiting_input, so a client that stops reading there has seen everything."""

import asyncio
import json

from core.engine import meta_tools
from core.session import Session, SessionState
from models.messages import Role


class FakeSessions:
    def __init__(self):
        self.saved = []

    async def add_message(self, session_id, message):
        self.saved.append(message)


class FakeStore:
    def __init__(self):
        self.sessions = FakeSessions()


def ask(question="Which invoice?"):
    session, store = Session("s1"), FakeStore()
    stop = asyncio.run(meta_tools.handle(session, store, "call-1", "ask_user", {"question": question}))
    return session, store, stop


def test_question_is_sent_as_text_and_awaiting_input_comes_last():
    session, _, stop = ask()

    assert stop is True
    assert [e.event for e in session._event_log] == ["text_delta", "session.awaiting_input"]
    assert session._event_log[0].data.text == "Which invoice?"
    assert session.state == SessionState.awaiting_input


def test_question_is_stored_so_it_shows_in_history_and_the_model_sees_it():
    session, store, _ = ask()

    assistant, tool = store.sessions.saved
    assert assistant.role == Role.assistant
    assert assistant.content == "Which invoice?"
    assert assistant.tool_calls[0]["id"] == "call-1"
    assert json.loads(assistant.tool_calls[0]["function"]["arguments"]) == {"question": "Which invoice?"}
    assert tool.role == Role.tool and tool.tool_call_id == "call-1"
    assert session.messages == [assistant, tool]


def test_text_streamed_before_the_question_stays_in_front_of_it():
    session, store = Session("s1"), FakeStore()
    asyncio.run(meta_tools.handle(session, store, "call-1", "ask_user", {"question": "Which?"}, content="I found two."))

    assert store.sessions.saved[0].content == "I found two.\n\nWhich?"
    assert session._event_log[0].data.text == "\n\nWhich?"


def test_other_meta_tools_keep_the_streamed_text_with_their_call():
    session, store = Session("s1"), FakeStore()
    args = {"goal": "g", "steps": [{"id": "1", "description": "d"}]}
    asyncio.run(meta_tools.handle(session, store, "call-1", "create_plan", args, content="Planning."))

    assistant = store.sessions.saved[0]
    assert assistant.content == "Planning." and assistant.tool_calls[0]["function"]["name"] == "create_plan"
