from collections.abc import AsyncGenerator

from openai import OpenAI

from .base import BaseProvider


class GLMProvider(BaseProvider):
    """
    GLM-4 Provider (xopglm47blth2).

    Key differences from other providers:
    - Returns `reasoning_content` field natively (no enable_thinking needed)
    - Uses v2 endpoint (https://maas-api.cn-huabei-1.xf-yun.com/v2)
    - Supports native tool calling
    """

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
            raise Exception(f"GLM: {e}") from e

    async def complete(self, messages: list[dict], **kwargs) -> str:
        try:
            response = self.client.chat.completions.create(
                model=self.model_id,
                messages=messages,
                max_tokens=self.max_tokens,
                temperature=self.temperature,
                stream=False,
            )
            return response.choices[0].message.content or ""
        except Exception as e:
            raise Exception(f"GLM: {e}") from e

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
                "content": msg.content or "",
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
            raise Exception(f"GLM: {e}") from e

    async def complete_with_reasoning(self, messages: list[dict], **kwargs) -> tuple[str, str]:
        """
        Complete and return both reasoning_content and final content.
        GLM returns reasoning_content natively without any special parameter.

        Returns:
            (reasoning_content, content) — both may be empty strings
        """
        try:
            response = self.client.chat.completions.create(
                model=self.model_id,
                messages=messages,
                max_tokens=self.max_tokens,
                temperature=self.temperature,
                stream=False,
            )
            raw = response.model_dump()
            msg = raw["choices"][0]["message"]
            reasoning = msg.get("reasoning_content") or ""
            content = msg.get("content") or ""
            return reasoning, content
        except Exception as e:
            raise Exception(f"GLM: {e}") from e
