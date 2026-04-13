"""
delegate_task tool — spawns an isolated SubAgent to handle a sub-task.

The Main Agent calls this tool when it wants to delegate a task to a SubAgent.
The SubAgent runs with its own isolated context (no shared history), using the
same tools and provider as the Main Agent.

SubAgent results are returned as a tool result string that the Main Agent can
reason over and incorporate into its final response.
"""

from __future__ import annotations

import asyncio
import uuid
from typing import Any, Optional

from backend.tools.base import BaseTool


class DelegateTaskTool(BaseTool):
    """
    Spawn an isolated SubAgent to handle a sub-task in parallel or sequentially.

    The SubAgent gets:
    - Its own isolated conversation history
    - The same tools and provider as the Main Agent
    - A fresh system prompt focused on the delegated task

    Use this when:
    - The task can be decomposed into independent sub-tasks
    - You want to research multiple topics in parallel
    - You need a clean-slate agent without the current conversation history
    """

    def __init__(self, provider, registry, role_providers: Optional[dict] = None,
                 parent_session_id: str = "main"):
        self._provider = provider
        self._registry = registry
        self._role_providers = role_providers or {}
        self._parent_session_id = parent_session_id

    @property
    def name(self) -> str:
        return "delegate_task"

    @property
    def schema(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": "delegate_task",
                "description": (
                    "将一个子任务委派给独立的 SubAgent 执行。SubAgent 拥有独立的对话历史，"
                    "不会受当前对话上下文影响。适合用于：分解复杂任务、并行研究多个话题、"
                    "需要全新视角处理子问题时。SubAgent 执行完毕后将结果返回给你。"
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "task": {
                            "type": "string",
                            "description": "委派给 SubAgent 的任务描述（完整、清晰，SubAgent 没有当前对话的上下文）"
                        },
                        "context": {
                            "type": "string",
                            "description": "提供给 SubAgent 的额外上下文信息（可选），例如相关文件路径、背景知识等"
                        },
                        "cwd": {
                            "type": "string",
                            "description": "SubAgent 工作目录（可选，默认 '/'）"
                        }
                    },
                    "required": ["task"]
                }
            }
        }

    async def execute(self, task: str, context: str = "", cwd: str = "/") -> Any:
        """
        Spawn a SubAgent, run the task, collect all output, and return as string.
        """
        from backend.agent.core import AgentCore
        from backend.agent.skills import SkillManager

        subagent_id = f"{self._parent_session_id}.sub.{uuid.uuid4().hex[:8]}"

        # Build the full prompt for the SubAgent
        if context:
            full_task = f"{task}\n\n附加上下文：\n{context}"
        else:
            full_task = task

        # Create isolated SubAgent (fresh context, no shared history)
        subagent = AgentCore(
            provider=self._provider,
            registry=self._registry,
            skills=SkillManager.__new__(SkillManager),  # empty skills (no /commands in subtasks)
            session_id=subagent_id,
            max_tokens=self._provider.max_tokens if hasattr(self._provider, "max_tokens") else 8192,
            role_providers=self._role_providers,
        )
        # Initialize empty skills cache so SkillManager doesn't crash
        subagent.skills._skills_cache = {}

        # Collect all SubAgent output
        output_parts = []
        async for chunk in subagent.run(full_task, cwd=cwd):
            output_parts.append(chunk)

        result = "".join(output_parts).strip()
        if not result:
            result = "(SubAgent 未产生输出)"

        return f"[SubAgent {subagent_id}] 执行完毕\n\n{result}"


class DelegateTasksTool(BaseTool):
    """
    Spawn multiple SubAgents in parallel to handle independent sub-tasks.
    All SubAgents run concurrently using asyncio.gather(), so total time
    is approximately the slowest subtask rather than the sum of all.
    """

    def __init__(self, provider, registry, role_providers: Optional[dict] = None,
                 parent_session_id: str = "main"):
        self._provider = provider
        self._registry = registry
        self._role_providers = role_providers or {}
        self._parent_session_id = parent_session_id

    @property
    def name(self) -> str:
        return "delegate_tasks"

    @property
    def schema(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": "delegate_tasks",
                "description": (
                    "并行启动多个独立的 SubAgent，同时执行多个子任务。"
                    "所有 SubAgent 并发运行，总耗时约等于最慢的那个子任务（而非累加）。"
                    "适合：同时分析多个文件、并行研究多个话题、独立完成互不依赖的子任务。"
                    "每个任务描述要完整清晰（SubAgent 没有当前对话上下文）。"
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "tasks": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "要并行执行的子任务列表，每个任务描述完整清晰，至少2个",
                            "minItems": 2,
                        },
                        "cwd": {
                            "type": "string",
                            "description": "所有 SubAgent 的工作目录（可选，默认 '/'）"
                        }
                    },
                    "required": ["tasks"]
                }
            }
        }

    async def _run_one(self, task: str, cwd: str, idx: int) -> str:
        """Run a single SubAgent for one task."""
        from backend.agent.core import AgentCore
        from backend.agent.skills import SkillManager

        subagent_id = f"{self._parent_session_id}.sub{idx}.{uuid.uuid4().hex[:8]}"
        subagent = AgentCore(
            provider=self._provider,
            registry=self._registry,
            skills=SkillManager.__new__(SkillManager),
            session_id=subagent_id,
            max_tokens=self._provider.max_tokens if hasattr(self._provider, "max_tokens") else 8192,
            role_providers=self._role_providers,
        )
        subagent.skills._skills_cache = {}

        output_parts = []
        async for chunk in subagent.run(task, cwd=cwd):
            output_parts.append(chunk)

        result = "".join(output_parts).strip()
        if not result:
            result = "(SubAgent 未产生输出)"
        return f"[SubAgent {subagent_id}] 执行完毕\n\n{result}"

    async def execute(self, tasks: list, cwd: str = "/") -> Any:
        """Run all tasks in parallel and return combined results."""
        results = await asyncio.gather(
            *[self._run_one(task, cwd, i) for i, task in enumerate(tasks)],
            return_exceptions=True,
        )
        parts = []
        for i, r in enumerate(results):
            if isinstance(r, Exception):
                parts.append(f"[SubAgent {i+1}] 执行失败: {str(r)}")
            else:
                parts.append(str(r))
        return "\n\n---\n\n".join(parts)
