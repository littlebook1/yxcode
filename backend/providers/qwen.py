from collections.abc import AsyncGenerator

from openai import OpenAI

from .base import BaseProvider


class QwenProvider(BaseProvider):
    def __init__(self, config: dict):
        super().__init__(config)
        self.client = OpenAI(api_key=self.api_key, base_url=self.base_url)

    async def stream(self, messages: list[dict], **kwargs) -> AsyncGenerator[str, None]:
        try:
            completion = self.client.chat.completions.create(
                model=self.model_id,
                messages=messages,
                max_tokens=self.max_tokens,
                temperature=self.temperature,
                stream=True,
            )
            for chunk in completion:
                if chunk.choices and chunk.choices[0].delta.content is not None:
                    yield chunk.choices[0].delta.content
        except Exception as e:
            raise Exception(f"Qwen: {e}") from e

    async def complete(self, messages: list[dict], **kwargs) -> str:
        try:
            response = self.client.chat.completions.create(
                model=self.model_id,
                messages=messages,
                max_tokens=self.max_tokens,
                temperature=self.temperature,
                stream=False,
            )
            return response.choices[0].message.content
        except Exception as e:
            raise Exception(f"Qwen: {e}") from e

    async def complete_with_tools(self, messages: list[dict], tools: list[dict], **kwargs) -> dict:
        try:
            response = self.client.chat.completions.create(
                model=self.model_id,
                messages=messages,
                tools=tools,
                max_tokens=self.max_tokens,
                temperature=self.temperature,
                stream=False,
            )
            msg = response.choices[0].message
            return {
                "content": msg.content,
                "tool_calls": [
                    {
                        "id": tc.id,
                        "type": tc.type,
                        "function": {
                            "name": tc.function.name,
                            "arguments": tc.function.arguments,
                        },
                    }
                    for tc in (msg.tool_calls or [])
                ],
            }
        except Exception as e:
            raise Exception(f"Qwen: {e}") from e
