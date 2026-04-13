import json
import re
from collections.abc import AsyncGenerator
from uuid import uuid4

from openai import OpenAI

from .base import BaseProvider


class DeepSeekProvider(BaseProvider):
    def __init__(self, config: dict):
        super().__init__(config)
        self.client = OpenAI(api_key=self.api_key, base_url=self.base_url)
        self._is_r1 = "r1" in self.model_id.lower()

    async def stream(self, messages: list[dict], **kwargs) -> AsyncGenerator[str, None]:
        try:
            completion = self.client.chat.completions.create(
                model=self.model_id,
                messages=messages,
                max_tokens=self.max_tokens,
                temperature=self.temperature,
                stream=True,
                **kwargs,
            )
            for chunk in completion:
                if chunk.choices and chunk.choices[0].delta.content is not None:
                    yield chunk.choices[0].delta.content
        except Exception as e:
            raise Exception(f"DeepSeek: {e}") from e

    async def complete(self, messages: list[dict], **kwargs) -> str:
        try:
            response = self.client.chat.completions.create(
                model=self.model_id,
                messages=messages,
                max_tokens=self.max_tokens,
                temperature=self.temperature,
                stream=False,
                **kwargs,
            )
            return response.choices[0].message.content
        except Exception as e:
            raise Exception(f"DeepSeek: {e}") from e

    async def complete_with_tools(self, messages: list[dict], tools: list[dict], **kwargs) -> dict:
        """
        Call LLM with tool-calling support.
        For R1 models: injects tool list into system prompt (prompt engineering fallback).
        For other DeepSeek models: uses native tools parameter.
        """
        if self._is_r1:
            return await self._complete_with_tools_r1(messages, tools, **kwargs)
        return await self._complete_with_tools_native(messages, tools, **kwargs)

    async def _complete_with_tools_native(self, messages: list[dict], tools: list[dict], **kwargs) -> dict:
        """Native tool calling for non-R1 DeepSeek models."""
        try:
            response = self.client.chat.completions.create(
                model=self.model_id,
                messages=messages,
                tools=tools,
                max_tokens=self.max_tokens,
                temperature=self.temperature,
                stream=False,
                **kwargs,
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
            raise Exception(f"DeepSeek: {e}") from e

    async def _complete_with_tools_r1(self, messages: list[dict], tools: list[dict], **kwargs) -> dict:
        """
        Prompt engineering fallback for R1: inject tool list into system prompt.
        R1 does not support the native `tools` parameter.
        """
        # Build tool descriptions
        tool_descriptions = []
        for t in tools:
            fn = t.get("function", t)
            tool_descriptions.append({
                "name": fn.get("name", ""),
                "description": fn.get("description", ""),
                "parameters": fn.get("parameters", {}),
            })

        tool_inject = (
            "如果需要调用工具，只输出以下 JSON（不要其他内容）：\n"
            '{"tool_call": {"name": "<工具名>", "arguments": {<参数>}}}\n\n'
            "可用工具：\n"
            + json.dumps(tool_descriptions, ensure_ascii=False, indent=2)
            + "\n\n如果不需要调用工具，直接用自然语言回答。"
        )

        # Inject into messages: prepend as system or append to existing system
        augmented_messages = list(messages)
        if augmented_messages and augmented_messages[0].get("role") == "system":
            augmented_messages[0] = {
                **augmented_messages[0],
                "content": augmented_messages[0]["content"] + "\n\n" + tool_inject,
            }
        else:
            augmented_messages.insert(0, {"role": "system", "content": tool_inject})

        try:
            reply = await self.complete(augmented_messages, **kwargs)
        except Exception as e:
            raise Exception(f"DeepSeek R1: {e}") from e

        # Try to parse JSON tool_call from reply
        tool_calls = self._parse_r1_tool_calls(reply)
        return {
            "content": None if tool_calls else reply,
            "tool_calls": tool_calls,
        }

    def _parse_r1_tool_calls(self, reply: str) -> list[dict]:
        """Parse tool_call JSON from R1 reply."""
        try:
            # Strip markdown code blocks if present
            clean = re.sub(r'```(?:json)?\s*', '', reply).replace('```', '').strip()

            # Search for {"tool_call": ...} pattern
            match = re.search(r'\{.*?"tool_call".*?\}', clean, re.DOTALL)
            if not match:
                # Also try original reply (sometimes model doesn't use code blocks)
                match = re.search(r'\{.*?"tool_call".*?\}', reply, re.DOTALL)
            if not match:
                return []
            data = json.loads(match.group())
            tc = data.get("tool_call", {})
            name = tc.get("name", "")
            arguments = tc.get("arguments", {})
            if not name:
                return []
            return [{
                "id": f"r1_{uuid4().hex[:8]}",
                "type": "function",
                "function": {
                    "name": name,
                    "arguments": json.dumps(arguments, ensure_ascii=False) if isinstance(arguments, dict) else str(arguments),
                },
            }]
        except Exception:
            return []
