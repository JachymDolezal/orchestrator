from openai import AsyncOpenAI
from pydantic_settings import BaseSettings

class RequestyProvider:

    def __init__(self, settings : BaseSettings):
        self.settings = settings
        self.client = AsyncOpenAI(
            api_key = settings.LITELLM_API_KEY,
            base_url = settings.LITELLM_BASE_URL,
        )
        self.model = settings.LITELLM_MODEL


    async def acompletion(self, messages, tools):
        stream = await self.client.chat.completions.create(
            model=self.model,
            messages=messages,
            tools=tools,
            stream=True
        )

        return stream
