from openai import OpenAI
from pydantic_settings import BaseSettings

class RequestyProvider():

    def __init__(self, settings : BaseSettings):
        self.settings = settings
        self.client = OpenAI(
            api_key = settings.LITELLM_API_KEY,
            base_url = settings.LITELLM_BASE_URL,
            tools

        )
        self.model = settings.LITELLM_MODEL

    async def acompletion(self, messages, tools):
        await stream = client.responses.create(
            model=self.model
            input=messages,
            tools=tools,
            stream=True
        )

        return stream
