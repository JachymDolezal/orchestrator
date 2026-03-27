"""LLM streaming wrapper — one turn of the agentic loop."""

import litellm

from config import Settings
from core.session import Session
from models.events import TextDeltaEvent, TextDeltaPayload
from models.messages import ModelMessage

settings = Settings()


async def stream_llm(
    session: Session,
    tools: list[dict],
) -> tuple[str, dict | None, str | None]:
    """
    Stream one LLM turn.

    Emits TextDeltaEvents to the session as chunks arrive.
    Returns (text_buffer, tool_call_buffer, finish_reason).
    tool_call_buffer has shape {"id": str, "name": str, "arguments": str}.
    """
    messages = [m.to_llm_dict() for m in session.messages]

    kwargs: dict = dict(
        model=settings.LITELLM_MODEL,
        api_key=settings.LITELLM_API_KEY,
        messages=messages,
        tools=tools or None,
        stream=True,
    )
    if settings.LITELLM_BASE_URL:
        kwargs["api_base"] = settings.LITELLM_BASE_URL

    response = await litellm.acompletion(**kwargs)

    text_buffer = ""
    tool_call_buffer: dict | None = None
    finish_reason: str | None = None

    async for chunk in response:
        choice = chunk.choices[0]
        delta = choice.delta

        if choice.finish_reason:
            finish_reason = choice.finish_reason

        if delta.content:
            text_buffer += delta.content
            await session.emit(TextDeltaEvent(data=TextDeltaPayload(text=delta.content)))

        if delta.tool_calls:
            tc = delta.tool_calls[0]
            if tool_call_buffer is None:
                tool_call_buffer = {"id": "", "name": "", "arguments": ""}
            if tc.id:
                tool_call_buffer["id"] = tc.id
            if tc.function:
                if tc.function.name:
                    tool_call_buffer["name"] += tc.function.name
                if tc.function.arguments:
                    tool_call_buffer["arguments"] += tc.function.arguments

    return text_buffer, tool_call_buffer, finish_reason
