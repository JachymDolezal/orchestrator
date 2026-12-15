from openai import AsyncOpenAI
from pydantic_settings import BaseSettings

class RequestyProvider:

    def __init__(self, settings : BaseSettings):
        self.settings = settings
        self.client = AsyncOpenAI(
            api_key = settings.LLM_API_KEY,
            base_url = settings.LLM_BASE_URL,
        )
        self.model = settings.LLM_MODEL


    async def acompletion(self, messages, tools, model=None):
        stream = await self.client.chat.completions.create(
            model=model or self.model,
            messages=messages,
            tools=tools,
            stream=True
        )

        return stream
