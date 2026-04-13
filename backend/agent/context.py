"""
Context Manager for session history and memory compression.
"""

import json
import time
import tiktoken
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from backend.providers.base import BaseProvider


class ContextManager:
    """Manages conversation history and automatic memory compression."""

    def __init__(self, max_tokens: int, provider: "BaseProvider", memory_provider: "BaseProvider | None" = None):
        """
        Initialize context manager.

        Args:
            max_tokens: Maximum token limit for the model
            provider: LLM provider (main chat provider)
            memory_provider: Optional dedicated provider for compression summaries.
                             Falls back to provider if not set.
        """
        self.max_tokens = max_tokens
        self.provider = provider
        # Use dedicated memory provider if available (e.g. spark_x1 for speed)
        self._memory_provider = memory_provider if memory_provider is not None else provider
        self._messages: list[dict] = []

        # Compression settings (can be made configurable later)
        self.compress_threshold = 0.6  # Trigger at 60% of max_tokens
        self.keep_recent_turns = 10    # Keep last 10 turns uncompressed
        self.summary_max_chars = 300   # Max summary length

        # Metadata for session listing
        self.created_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        self._compressed_summary: str | None = None

        # Initialize tiktoken encoder
        try:
            self._encoder = tiktoken.get_encoding("cl100k_base")
        except Exception:
            self._encoder = None

    def add_user(self, content: str):
        """Add a user message."""
        self._messages.append({
            "role": "user",
            "content": content
        })

    def add_assistant(self, content: str):
        """Add an assistant message."""
        self._messages.append({
            "role": "assistant",
            "content": content
        })

    def add_system(self, content: str):
        """Add a system message."""
        self._messages.append({
            "role": "system",
            "content": content
        })

    def add_tool_call(self, tool_call_id: str, name: str, arguments: str):
        """Add an assistant message with tool calls."""
        # Check if last message is assistant with tool_calls
        if self._messages and self._messages[-1].get("role") == "assistant" and "tool_calls" in self._messages[-1]:
            # Append to existing tool_calls
            self._messages[-1]["tool_calls"].append({
                "id": tool_call_id,
                "type": "function",
                "function": {
                    "name": name,
                    "arguments": arguments
                }
            })
        else:
            # Create new assistant message with tool_calls
            self._messages.append({
                "role": "assistant",
                "content": None,
                "tool_calls": [{
                    "id": tool_call_id,
                    "type": "function",
                    "function": {
                        "name": name,
                        "arguments": arguments
                    }
                }]
            })

    def add_tool_result(self, tool_call_id: str, result: str):
        """Add a tool result message."""
        self._messages.append({
            "role": "tool",
            "tool_call_id": tool_call_id,
            "content": result
        })

    @property
    def messages(self) -> list[dict]:
        """Get current message history."""
        return self._messages.copy()

    def _count_tokens(self) -> int:
        """
        Count tokens in current message history.
        Falls back to character-based estimation if tiktoken fails.
        """
        if not self._encoder:
            # Fallback: estimate tokens as chars * 0.3
            total_chars = sum(
                len(str(msg.get("content", "")))
                for msg in self._messages
            )
            return int(total_chars * 0.3)

        try:
            total = 0
            for msg in self._messages:
                # Count role tokens
                total += 4  # Overhead per message

                # Count content tokens
                content = msg.get("content")
                if content:
                    total += len(self._encoder.encode(str(content)))

                # Count tool_calls tokens
                if "tool_calls" in msg:
                    for tc in msg["tool_calls"]:
                        total += len(self._encoder.encode(tc["function"]["name"]))
                        total += len(self._encoder.encode(tc["function"]["arguments"]))

                # Count tool result tokens
                if msg.get("role") == "tool":
                    total += len(self._encoder.encode(msg.get("content", "")))

            return total
        except Exception:
            # Fallback on any error
            total_chars = sum(
                len(str(msg.get("content", "")))
                for msg in self._messages
            )
            return int(total_chars * 0.3)

    async def _generate_summary(self, messages_to_compress: list[dict]) -> str:
        """
        Generate a summary of messages using LLM.
        Falls back to rule-based summary on failure.
        """
        try:
            # Build prompt for summarization
            conversation_text = []
            for msg in messages_to_compress:
                role = msg.get("role", "unknown")
                content = msg.get("content", "")

                if role == "user":
                    conversation_text.append(f"用户: {content}")
                elif role == "assistant":
                    if content:
                        conversation_text.append(f"助手: {content}")
                    if "tool_calls" in msg:
                        tools = [tc["function"]["name"] for tc in msg["tool_calls"]]
                        conversation_text.append(f"助手调用工具: {', '.join(tools)}")
                elif role == "tool":
                    conversation_text.append(f"工具结果: {content[:100]}...")

            prompt = f"""请将以下对话历史压缩为一段简洁的摘要（不超过{self.summary_max_chars}字）：

{chr(10).join(conversation_text)}

要求：
1. 保留关键信息（讨论的主题、重要决策、工具调用结果）
2. 使用中文
3. 不超过{self.summary_max_chars}字
4. 只输出摘要内容，不要其他说明"""

            summary = await self._memory_provider.complete([
                {"role": "user", "content": prompt}
            ])

            # Truncate if too long
            if len(summary) > self.summary_max_chars:
                summary = summary[:self.summary_max_chars] + "..."

            return summary.strip()

        except Exception:
            # Fallback: rule-based summary
            return self._generate_fallback_summary(messages_to_compress)

    def _generate_fallback_summary(self, messages: list[dict]) -> str:
        """Generate a simple rule-based summary when LLM fails."""
        user_msgs = sum(1 for m in messages if m.get("role") == "user")
        assistant_msgs = sum(1 for m in messages if m.get("role") == "assistant")
        tool_calls = sum(
            len(m.get("tool_calls", []))
            for m in messages
            if "tool_calls" in m
        )

        # Extract tool names
        tools_used = set()
        for m in messages:
            if "tool_calls" in m:
                for tc in m["tool_calls"]:
                    tools_used.add(tc["function"]["name"])

        summary_parts = [
            f"历史对话包含 {user_msgs} 条用户消息和 {assistant_msgs} 条助手回复"
        ]

        if tool_calls > 0:
            summary_parts.append(f"共调用 {tool_calls} 次工具")
            if tools_used:
                summary_parts.append(f"使用的工具: {', '.join(sorted(tools_used))}")

        return "。".join(summary_parts) + "。"

    async def compress_if_needed(self) -> bool:
        """
        Check if compression is needed and perform it.
        Returns True if compression was performed.
        """
        # Need at least some messages to compress
        if len(self._messages) <= self.keep_recent_turns * 2:
            return False

        # Count current tokens
        current_tokens = self._count_tokens()
        threshold = int(self.max_tokens * self.compress_threshold)

        if current_tokens <= threshold:
            return False

        # Perform compression
        try:
            # Separate system messages, messages to compress, and recent messages
            system_messages = [m for m in self._messages if m.get("role") == "system"]
            non_system_messages = [m for m in self._messages if m.get("role") != "system"]

            # Keep recent turns (count user+assistant pairs as turns)
            recent_count = self.keep_recent_turns * 2  # Approximate
            if len(non_system_messages) <= recent_count:
                # Not enough to compress
                return False

            messages_to_compress = non_system_messages[:-recent_count]
            recent_messages = non_system_messages[-recent_count:]

            # Generate summary (with built-in fallback)
            summary = await self._generate_summary(messages_to_compress)

            # Rebuild message list
            new_messages = system_messages.copy()
            new_messages.append({
                "role": "system",
                "content": f"[对话历史摘要] {summary}"
            })
            new_messages.extend(recent_messages)

            self._messages = new_messages
            return True

        except Exception as e:
            # Emergency fallback: use rule-based summary if _generate_summary completely failed
            try:
                system_messages = [m for m in self._messages if m.get("role") == "system"]
                non_system_messages = [m for m in self._messages if m.get("role") != "system"]

                recent_count = self.keep_recent_turns * 2
                if len(non_system_messages) <= recent_count:
                    return False

                messages_to_compress = non_system_messages[:-recent_count]
                recent_messages = non_system_messages[-recent_count:]

                # Use fallback summary
                summary = self._generate_fallback_summary(messages_to_compress)

                new_messages = system_messages.copy()
                new_messages.append({
                    "role": "system",
                    "content": f"[对话历史摘要] {summary}"
                })
                new_messages.extend(recent_messages)

                self._messages = new_messages
                return True
            except Exception:
                pass

            # Last resort: just drop oldest messages
            try:
                system_messages = [m for m in self._messages if m.get("role") == "system"]
                non_system_messages = [m for m in self._messages if m.get("role") != "system"]

                # Keep only recent messages
                keep_count = max(20, self.keep_recent_turns * 2)
                if len(non_system_messages) > keep_count:
                    self._messages = system_messages + non_system_messages[-keep_count:]
                    return True
            except Exception:
                pass

            return False

    def reset_memory(self):
        """Clear only the compressed summary, keep recent message history."""
        self._compressed_summary = None
        # Remove any system messages that are compression summaries
        self._messages = [
            m for m in self._messages
            if not (m.get("role") == "system" and str(m.get("content", "")).startswith("[对话历史摘要]"))
        ]

    @property
    def message_count(self) -> int:
        """Number of meaningful user messages (skip skill-expanded content)."""
        return sum(
            1 for m in self._messages
            if m.get("role") == "user"
            and not str(m.get("content", "")).startswith("[Skill目录")
        )

    @property
    def preview(self) -> str:
        """First meaningful user message as preview (skip skill-expanded content)."""
        for m in self._messages:
            if m.get("role") == "user":
                content = str(m.get("content", ""))
                # Skip skill-expanded content injected by SkillManager
                if content.startswith("[Skill目录"):
                    continue
                return content[:80] + ("..." if len(content) > 80 else "")
        return ""

    def clear(self):
        """Clear all messages."""
        self._messages.clear()

    def to_dict(self) -> dict:
        """Serialize context to a JSON-serializable dict."""
        return {
            "created_at": self.created_at,
            "messages": self._messages,
        }

    def load_from_dict(self, data: dict):
        """Restore context from a previously serialized dict."""
        self.created_at = data.get("created_at", self.created_at)
        self._messages = data.get("messages", [])
