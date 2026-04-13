from collections.abc import AsyncGenerator

import openai

from .base import BaseProvider


class SparkProvider(BaseProvider):
    def __init__(self, config: dict):
        super().__init__(config)
        self._client = openai.OpenAI(
            api_key=self.api_key,
            base_url=self.base_url,
        )

    async def stream(self, messages: list[dict], **kwargs) -> AsyncGenerator[str, None]:
        try:
            response = self._client.chat.completions.create(
                model=self.model_id,
                messages=messages,
                max_tokens=self.max_tokens,
                temperature=self.temperature,
                stream=True,
                **kwargs,
            )
            for chunk in response:
                delta = chunk.choices[0].delta
                if delta.content:
                    yield delta.content
        except Exception as e:
            raise RuntimeError(f"Spark: {e}") from e

    async def complete(self, messages: list[dict], **kwargs) -> str:
        try:
            response = self._client.chat.completions.create(
                model=self.model_id,
                messages=messages,
                max_tokens=self.max_tokens,
                temperature=self.temperature,
                stream=False,
                **kwargs,
            )
            return response.choices[0].message.content or ""
        except Exception as e:
            raise RuntimeError(f"Spark: {e}") from e

    async def complete_with_tools(self, messages: list[dict], tools: list[dict], **kwargs) -> dict:
        try:
            response = self._client.chat.completions.create(
                model=self.model_id,
                messages=messages,
                tools=tools,
                max_tokens=self.max_tokens,
                temperature=self.temperature,
                stream=False,
                **kwargs,
            )
            msg = response.choices[0].message
            result: dict = {"content": msg.content or ""}
            if msg.tool_calls:
                result["tool_calls"] = [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.function.name,
                            "arguments": tc.function.arguments,
                        },
                    }
                    for tc in msg.tool_calls
                ]
            return result
        except Exception as e:
            raise RuntimeError(f"Spark: {e}") from e
