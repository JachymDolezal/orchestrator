"""LLM streaming wrapper — one turn of the agentic loop."""

import logging

from core.providers.requesty import RequestyProvider

from config import Settings

log = logging.getLogger(__name__)
from core.session import Session
from models.events import TextDeltaEvent, TextDeltaPayload
from models.messages import ModelMessage

class Agent:
    def __init__(self, settings: Settings):
        self.settings = settings

        self.llm_provider = RequestyProvider(settings=self.settings)

    # TODO: make this a normal service and DI not this bullshit
    async def stream_llm(
        self,
        session: Session,
        tools: list[dict],
    ) -> tuple[str, list[dict], str | None]:
        """
        Stream one LLM turn.

        Emits TextDeltaEvents to the session as chunks arrive.
        Returns (text_buffer, tool_call_list, finish_reason).

        tool_call_list is ordered by call index; each entry has shape
        {"id": str, "name": str, "arguments": str}.
        Handles parallel tool calls correctly — each call is accumulated
        in its own buffer keyed by the streaming index.
        """
        messages = []
        if session.system_prompt:
            messages.append({"role": "system", "content": session.system_prompt})
        messages += [m.to_llm_dict() for m in session.messages]

        model = session.model or self.settings.LLM_MODEL
        log.info("[%s] LLM request — model=%s messages=%d tools=%d",
                session.session_id, model, len(messages), len(tools))


        response = await self.llm_provider.acompletion(messages,tools)

        text_buffer = ""
        tool_call_map: dict[int, dict] = {}  # streaming index → buffer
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
                for tc in delta.tool_calls:
                    idx = tc.index if tc.index is not None else 0
                    if idx not in tool_call_map:
                        tool_call_map[idx] = {"id": "", "name": "", "arguments": ""}
                    buf = tool_call_map[idx]
                    if tc.id:
                        buf["id"] = tc.id
                    if tc.function:
                        if tc.function.name:
                            buf["name"] += tc.function.name
                        if tc.function.arguments:
                            buf["arguments"] += tc.function.arguments

        tool_call_list = [tool_call_map[i] for i in sorted(tool_call_map)]
        return text_buffer, tool_call_list, finish_reason
