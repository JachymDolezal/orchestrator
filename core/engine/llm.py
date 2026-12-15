"""LLM streaming wrapper — one turn of the agentic loop."""

import logging
import uuid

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


        response = await self.llm_provider.acompletion(messages, tools, model)

        text_buffer = ""
        tool_call_map: dict[int, dict] = {}  # streaming index → buffer
        index_of_id: dict[str, int] = {}
        last_index = 0
        finish_reason: str | None = None

        async for chunk in response:
            if not chunk.choices:  # e.g. a final usage-only chunk
                continue
            choice = chunk.choices[0]
            delta = choice.delta

            if choice.finish_reason:
                finish_reason = choice.finish_reason

            if delta.content:
                text_buffer += delta.content
                await session.emit(TextDeltaEvent(data=TextDeltaPayload(text=delta.content)))

            if delta.tool_calls:
                for tc in delta.tool_calls:
                    # Some providers send no index: a new id then starts a new call.
                    if tc.index is not None:
                        idx = tc.index
                    elif tc.id and tc.id not in index_of_id:
                        idx = max(tool_call_map, default=-1) + 1
                    elif tc.id:
                        idx = index_of_id[tc.id]
                    else:
                        idx = last_index
                    last_index = idx
                    if tc.id:
                        index_of_id[tc.id] = idx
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
        # Some providers send no id; a call and its result must still match in the history.
        for buf in tool_call_list:
            if not buf["id"]:
                buf["id"] = f"call_{uuid.uuid4().hex[:24]}"
        return text_buffer, tool_call_list, finish_reason
