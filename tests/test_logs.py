"""Every log line is one JSON object carrying the user and session it is for (R10)."""

import asyncio
import json
import logging

from core import logs


def format_line(msg="hello", **extra) -> dict:
    record = logging.LogRecord("engine", logging.INFO, __file__, 1, msg, None, None)
    record.__dict__.update(extra)
    return json.loads(logs.JsonFormatter().format(record))


def test_a_line_is_json_with_the_bound_user_and_session():
    async def in_a_turn():
        logs.bind(user_id="user-1", session_id="s1")
        return format_line("tool=x OK", approval="a1")

    line = asyncio.run(in_a_turn())

    assert line["msg"] == "tool=x OK"
    assert line["level"] == "INFO" and line["logger"] == "engine"
    assert line["user_id"] == "user-1" and line["session_id"] == "s1"
    assert line["approval"] == "a1"


def test_binding_stays_in_its_own_task():
    async def main():
        async def turn():
            logs.bind(user_id="user-1", session_id="s1")
        await asyncio.create_task(turn())
        return format_line()

    line = asyncio.run(main())

    assert "user_id" not in line and "session_id" not in line
