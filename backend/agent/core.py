"""
Agent Core - Tool-call loop implementation with comprehensive error handling.
"""

import json
import time
import asyncio
from pathlib import Path
from typing import AsyncIterator, Optional, Any
from collections.abc import AsyncIterator as AsyncIteratorType

from backend.providers.base import BaseProvider
from backend.tools.base import ToolRegistry
from backend.agent.context import ContextManager
from backend.agent.skills import SkillManager
from backend.agent.prompt import get_system_prompt


def _format_tool_label(tool_name: str, args: dict) -> str:
    """
    Format a CC-style tool label for display.
    e.g. "Read backend/agent/core.py"  "Edit func.py  Added 14 lines"
    """
    _labels = {
        "read_file":      lambda a: f"Read  {a.get('path', '')}",
        "write_file":     lambda a: f"Write  {a.get('path', '')}",
        "edit_file":      lambda a: f"Edit  {a.get('path', '')}",
        "list_dir":       lambda a: f"List  {a.get('path', '.')}",
        "find_files":     lambda a: f"Find  {a.get('pattern', '')}",
        "get_file_tree":  lambda a: f"Tree  {a.get('path', '.')}",
        "search_code":    lambda a: f"Search  {a.get('pattern', '')}",
        "execute_python": lambda a: f"Run Python  {a.get('script_path') or '(inline)'}",
        "run_tests":      lambda a: f"Run Tests  {a.get('test_path', '.')}",
        "shell_exec":     lambda a: f"Shell  {a.get('command', '')[:60]}",
        "conda_ops":      lambda a: f"Conda  {a.get('command', '')[:60]}",
        "web_search":     lambda a: f"Search  {a.get('query', '')[:60]}",
        "web_fetch":      lambda a: f"Fetch  {a.get('url', '')[:60]}",
        "delegate_task":  lambda a: f"SubAgent  {a.get('task', '')[:60]}",
        "delegate_tasks": lambda a: f"SubAgents  {len(a.get('tasks', []))} 个并行任务",
    }
    fn = _labels.get(tool_name)
    if fn:
        try:
            return fn(args)
        except Exception:
            pass
    return tool_name


class AgentCore:
    """
    Core agent implementation with tool-call loop.

    Features:
    - Tool-call loop with LLM
    - Streaming output
    - Error handling and retry logic
    - Infinite loop detection
    - Audit logging
    - Skills support
    """

    # Constants
    MAX_ITERATIONS = 30  # Maximum tool-call iterations
    MAX_RETRIES = 3      # Maximum retries for LLM calls
    RETRY_DELAY = 1.0    # Delay between retries (seconds)

    def __init__(
        self,
        provider: BaseProvider,
        registry: ToolRegistry,
        skills: SkillManager,
        session_id: str,
        max_tokens: int,
        audit_log_path: Optional[str] = None,
        role_providers: Optional[dict] = None,
    ):
        """
        Initialize AgentCore.

        Args:
            provider: LLM provider instance (main chat provider)
            registry: Tool registry with all available tools
            skills: Skills manager for /skill commands
            session_id: Unique session identifier
            max_tokens: Maximum tokens for the model
            audit_log_path: Path to audit log file (optional)
            role_providers: Optional dict of role-specific providers
                            e.g. {"memory": spark_provider, "reasoning": r1_provider}
        """
        self.provider = provider
        self.registry = registry
        self.skills = skills
        self.session_id = session_id
        self.role_providers = role_providers or {}

        # abort / confirm state
        self._abort_flag: bool = False
        self._confirm_events: dict[str, asyncio.Event] = {}
        self._confirm_results: dict[str, bool] = {}

        # Use dedicated memory provider if available (spark_x1 is fastest)
        memory_provider = self.role_providers.get("memory", None)
        self.context = ContextManager(max_tokens, provider, memory_provider=memory_provider)
        self.audit_log_path = audit_log_path or self._get_default_audit_path()

        # Register delegate_task tool (needs provider + registry refs, injected here)
        self._register_delegate_tool()

        # Ensure audit log directory exists
        Path(self.audit_log_path).parent.mkdir(parents=True, exist_ok=True)

    def _get_default_audit_path(self) -> str:
        """Get default audit log path."""
        # Try user home directory first
        home = Path.home()
        ccmin_dir = home / ".ccmin" / "logs"
        try:
            ccmin_dir.mkdir(parents=True, exist_ok=True)
            return str(ccmin_dir / "audit.log")
        except Exception:
            # Fallback to project directory
            return "logs/audit.log"

    def _register_delegate_tool(self):
        """Inject delegate_task and delegate_tasks tools into registry."""
        try:
            from backend.tools.delegate import DelegateTaskTool, DelegateTasksTool
            delegate = DelegateTaskTool(
                provider=self.provider,
                registry=self.registry,
                role_providers=self.role_providers,
                parent_session_id=self.session_id,
            )
            self.registry.register(delegate)
            delegate_tasks = DelegateTasksTool(
                provider=self.provider,
                registry=self.registry,
                role_providers=self.role_providers,
                parent_session_id=self.session_id,
            )
            self.registry.register(delegate_tasks)
        except Exception:
            pass  # Non-fatal: agent works without delegate tools

    async def run(
        self,
        user_message: str,
        current_file: Optional[str] = None,
        cwd: str = "/"
    ) -> AsyncIterator[str]:
        """
        Main agent loop - processes user message and yields streaming output.

        Args:
            user_message: User's input message
            current_file: Path to currently open file (optional)
            cwd: Current working directory

        Yields:
            Streaming text output (tool calls and LLM responses)
        """
        try:
            # Step 1: Check if this is a /skill command (explicit) or implicit intent
            if self.skills.is_skill_command(user_message):
                skill_name, user_extra = self.skills.parse_command(user_message)
            else:
                # Implicit intent detection (e.g. "帮我review这段代码")
                implicit_skill = self.skills.match_intent(user_message)
                if implicit_skill:
                    skill_name = implicit_skill
                    user_extra = user_message
                else:
                    skill_name = None

            if skill_name:
                # Read current file if specified
                file_content = None
                if current_file:
                    file_content = await self._read_file_if_exists(current_file)

                # Expand skill template
                expanded = self.skills.expand(skill_name, user_extra, current_file, file_content)

                # If skill doesn't exist, return error message
                if expanded.startswith("❌"):
                    yield expanded
                    return

                user_message = expanded

                # /reason skill: use reasoning provider if available
                if skill_name == "reason" and "reasoning" in self.role_providers:
                    reasoning_provider = self.role_providers["reasoning"]
                    yield "\n[深度推理模式] 使用思维链推理...\n\n"
                    try:
                        if hasattr(reasoning_provider, "complete_with_reasoning"):
                            reasoning, content = await reasoning_provider.complete_with_reasoning(
                                [{"role": "user", "content": user_message}]
                            )
                            if reasoning:
                                yield f"**思维链：**\n{reasoning}\n\n---\n\n"
                            yield content
                        else:
                            async for chunk in reasoning_provider.stream(
                                [{"role": "user", "content": user_message}]
                            ):
                                yield chunk
                    except Exception:
                        async for chunk in reasoning_provider.stream(
                            [{"role": "user", "content": user_message}]
                        ):
                            yield chunk
                    return

            # Step 2: Add system prompt (first message only)
            if len(self.context.messages) == 0:
                system_prompt = get_system_prompt(self.registry, current_file, cwd)
                self.context.add_system(system_prompt)

            # Step 3: Add user message; snapshot length for rollback on failure
            snapshot_len = len(self.context._messages)
            self.context.add_user(user_message)

            # Step 4: Tool-call loop
            iteration = 0
            llm_failed = False
            while iteration < self.MAX_ITERATIONS:
                # Compress history if needed
                compressed = await self.context.compress_if_needed()
                if compressed:
                    yield "\n[系统] 对话历史已压缩以节省 token\n\n"

                # Call LLM with retry logic
                response = await self._call_llm_with_retry()

                if response is None:
                    # Rollback context to pre-request state so next message isn't poisoned
                    self.context._messages = self.context._messages[:snapshot_len]
                    yield "\n[错误] LLM 调用失败，请稍后重试。\n"
                    llm_failed = True
                    break

                # Check for tool calls
                tool_calls = response.get("tool_calls", [])

                if not tool_calls:
                    # No tool calls - final response
                    content = response.get("content") or ""
                    self.context.add_assistant(content)
                    yield content
                    break

                # Add assistant message with all tool calls first
                for tc in tool_calls:
                    self.context.add_tool_call(
                        tc["id"],
                        tc["function"]["name"],
                        tc["function"]["arguments"]
                    )

                # Process tool calls
                for tc in tool_calls:
                    tool_name = tc["function"]["name"]
                    tool_id = tc["id"]

                    try:
                        arguments = json.loads(tc["function"]["arguments"])
                    except json.JSONDecodeError as e:
                        # Try to fix common JSON errors
                        fixed_args = self._fix_json(tc["function"]["arguments"])
                        try:
                            arguments = json.loads(fixed_args)
                        except json.JSONDecodeError:
                            error_msg = f"参数解析失败: {e}"
                            yield f"\n[工具调用失败] {tool_name}\n错误: {error_msg}\n\n"
                            self.context.add_tool_result(tool_id, f"Error: {error_msg}")
                            continue

                    # Display tool call — CC-style: "Edit func.py" / "Read run.py"
                    display_label = _format_tool_label(tool_name, arguments)
                    yield f"\n[工具调用] {tool_name} {json.dumps(arguments, ensure_ascii=False)}\n"
                    yield f"● {display_label}\n"

                    # Execute tool with error handling
                    start_time = time.time()
                    result = await self._execute_tool_with_retry(tool_name, arguments)
                    duration_ms = int((time.time() - start_time) * 1000)

                    # Log to audit
                    self._log_tool_call(tool_name, arguments, result, duration_ms)

                    # Display result (truncated) — include tool_name for run_structured() parsing
                    result_str = str(result)
                    if len(result_str) > 500:
                        display_result = result_str[:500] + "...(已截断)"
                    else:
                        display_result = result_str

                    yield f"[工具结果] {tool_name}: {display_result}\n\n"

                    # Add tool result to context
                    self.context.add_tool_result(tool_id, result_str)

                iteration += 1

            # Check if we hit max iterations
            if iteration >= self.MAX_ITERATIONS:
                yield f"\n[警告] 达到最大工具调用次数限制（{self.MAX_ITERATIONS}次），已终止。\n"
                yield "提示：任务可能过于复杂，建议拆分为多个小任务。\n"

        except Exception as e:
            yield f"\n[系统错误] {type(e).__name__}: {e}\n"

    async def _call_llm_with_retry(self) -> Optional[dict]:
        """
        Call LLM with retry logic.

        Returns:
            Response dict or None if all retries failed
        """
        last_error = None

        for attempt in range(self.MAX_RETRIES):
            try:
                response = await self.provider.complete_with_tools(
                    messages=self.context.messages,
                    tools=self.registry.all_schemas()
                )
                return response

            except Exception as e:
                last_error = e
                if attempt < self.MAX_RETRIES - 1:
                    await asyncio.sleep(self.RETRY_DELAY)

        # All retries failed
        return None

    async def _execute_tool_with_retry(self, tool_name: str, args: dict) -> str:
        """
        Execute tool with error handling.

        Args:
            tool_name: Name of the tool to execute
            args: Tool arguments

        Returns:
            Tool result as string (or error message)
        """
        try:
            # Validate and cast parameters
            result = await self.registry.execute(tool_name, args)

            # Convert result to string
            if result is None:
                return "(执行成功，无返回值)"

            return str(result)

        except Exception as e:
            error_msg = f"Error: {type(e).__name__}: {e}"
            return error_msg

    async def _read_file_if_exists(self, file_path: str) -> Optional[str]:
        """
        Read file content if it exists (for skill expansion).

        Args:
            file_path: Path to file

        Returns:
            File content or None if file doesn't exist
        """
        try:
            tool = self.registry.get_tool("read_file")
            if tool:
                result = await tool.execute(path=file_path)
                return str(result)
        except Exception:
            pass

        return None

    def _fix_json(self, json_str: str) -> str:
        """
        Try to fix common JSON formatting errors.

        Args:
            json_str: Potentially malformed JSON string

        Returns:
            Fixed JSON string (best effort)
        """
        # Remove trailing commas
        json_str = json_str.replace(",}", "}").replace(",]", "]")

        # Add missing quotes around keys (simple heuristic)
        # This is a basic fix - more sophisticated parsing would be needed for complex cases

        return json_str

    def _log_tool_call(self, tool_name: str, args: dict, result: Any, duration_ms: int):
        """
        Write tool call to audit log.

        Args:
            tool_name: Name of the tool
            args: Tool arguments
            result: Tool result
            duration_ms: Execution duration in milliseconds
        """
        try:
            log_entry = {
                "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime()),
                "session_id": self.session_id,
                "tool": tool_name,
                "args": args,
                "result": "success" if not str(result).startswith("Error") else "error",
                "duration_ms": duration_ms
            }

            # Add output for certain tools
            if tool_name in ["execute_python", "run_tests", "shell_exec", "conda_ops"]:
                output = str(result)
                if len(output) > 1000:
                    output = output[:1000] + "...(truncated)"
                log_entry["output"] = output

            # Write to log file (append mode)
            with open(self.audit_log_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(log_entry, ensure_ascii=False) + "\n")

        except Exception:
            # Silently fail - audit logging should not break the agent
            pass

    def _log_error(self, message: str):
        """Log error message to audit log."""
        try:
            log_entry = {
                "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime()),
                "session_id": self.session_id,
                "level": "error",
                "message": message
            }
            with open(self.audit_log_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(log_entry, ensure_ascii=False) + "\n")
        except Exception:
            pass

    async def _read_file_if_exists(self, file_path: str) -> Optional[str]:
        """
        Read file content if it exists.

        Args:
            file_path: Path to file

        Returns:
            File content or None if file doesn't exist
        """
        try:
            # Use read_file tool if available
            if self.registry.has_tool("read_file"):
                result = await self.registry.execute("read_file", {"path": file_path})
                return str(result) if result else None
        except Exception:
            pass
        return None

    def _fix_json(self, json_str: str) -> str:
        """
        Attempt to fix common JSON formatting errors.

        Args:
            json_str: Potentially malformed JSON string

        Returns:
            Fixed JSON string (best effort)
        """
        # Remove trailing commas before } or ]
        json_str = json_str.replace(",}", "}").replace(",]", "]")

        # Add missing quotes around unquoted keys (simple heuristic)
        # This is a best-effort fix and may not work for all cases

        return json_str

    def reset(self):
        """Clear session history."""
        self.context.clear()

    def abort(self):
        """Signal the current agent loop to stop after the current iteration."""
        self._abort_flag = True

    def set_confirm_result(self, confirm_id: str, approved: bool):
        """Called from /confirm endpoint to resume a paused tool call."""
        self._confirm_results[confirm_id] = approved
        event = self._confirm_events.get(confirm_id)
        if event:
            event.set()

    async def run_structured(
        self,
        user_message: str,
        current_file: Optional[str] = None,
        cwd: str = "/",
        attached_files: Optional[list[str]] = None,
        model_override: Optional[str] = None,
        mode: str = "auto",
    ) -> AsyncIterator[dict]:
        """
        Run agent with structured JSON event output (for FastAPI SSE).

        Supports:
        - attached_files: read and append to context
        - model_override: use single model for all roles
        - mode: "auto" | "confirm" | "plan"
          - plan: write_file and edit_file are excluded from tool schemas
          - confirm: write_file and edit_file require user confirmation via /confirm
        - abort: check _abort_flag at each iteration

        Yields events: text / tool_call / tool_label / tool_result / tool_confirm /
                       subagent_start / subagent_done / system / error / skill_triggered / done
        """
        # Reset abort flag for new request
        self._abort_flag = False

        # Handle model_override: swap provider for this run
        original_provider = self.provider
        if model_override:
            try:
                from backend.providers.registry import get_provider_by_name
                import yaml
                from pathlib import Path
                cfg_path = Path("config.yaml")
                if cfg_path.exists():
                    with cfg_path.open() as f:
                        cfg = yaml.safe_load(f)
                    overridden = get_provider_by_name(cfg, model_override)
                    self.provider = overridden
            except Exception:
                pass  # keep original provider on failure

        try:
            # Handle attached_files: build extra context string
            attached_context = ""
            if attached_files:
                parts = []
                for fp in attached_files:
                    try:
                        content = await self._read_file_if_exists(fp)
                        if content:
                            parts.append(f"[附加文件: {fp}]\n{content}")
                    except Exception:
                        pass
                if parts:
                    attached_context = "\n\n".join(parts)

            # Build effective user message
            effective_message = user_message
            if attached_context:
                effective_message = f"{user_message}\n\n{attached_context}"

            # For plan mode, temporarily filter write tools
            effective_mode = mode

            async for chunk in self._run_with_mode(
                effective_message, current_file, cwd, effective_mode
            ):
                event = self._parse_chunk_to_event(chunk)
                if event:
                    # Inject confirm flow for write tools in confirm mode
                    if effective_mode == "confirm" and event.get("type") == "tool_call":
                        tool_name = event.get("tool", "")
                        if tool_name in ("write_file", "edit_file"):
                            import uuid
                            confirm_id = str(uuid.uuid4())[:8]
                            ev = self._confirm_events[confirm_id] = asyncio.Event()
                            yield {
                                "type": "tool_confirm",
                                "confirm_id": confirm_id,
                                "tool": tool_name,
                                "path": event.get("args", {}).get("path", ""),
                            }
                            # Wait for user decision (up to 120s)
                            try:
                                await asyncio.wait_for(ev.wait(), timeout=120)
                            except asyncio.TimeoutError:
                                self._confirm_results[confirm_id] = False
                            approved = self._confirm_results.pop(confirm_id, False)
                            self._confirm_events.pop(confirm_id, None)
                            if not approved:
                                yield {"type": "system", "content": f"[已跳过] {tool_name}"}
                                continue
                    yield event
                    if self._abort_flag:
                        yield {"type": "system", "content": "[已中断]"}
                        break

        except Exception as e:
            yield {"type": "error", "content": f"Agent error: {str(e)}"}

        finally:
            self.provider = original_provider
            token_count = self.context._count_tokens()
            yield {"type": "done", "token_count": token_count}

    async def _run_with_mode(
        self,
        user_message: str,
        current_file: Optional[str],
        cwd: str,
        mode: str,
    ):
        """Wrapper around run() that applies plan-mode tool filtering."""
        if mode == "plan":
            # Temporarily remove write tools from registry for this call
            write_tools = {}
            for name in ("write_file", "edit_file"):
                if name in self.registry._tools:
                    write_tools[name] = self.registry._tools.pop(name)
            try:
                async for chunk in self.run(user_message, current_file, cwd):
                    yield chunk
            finally:
                self.registry._tools.update(write_tools)
        else:
            async for chunk in self.run(user_message, current_file, cwd):
                yield chunk

    def _parse_chunk_to_event(self, chunk: str) -> Optional[dict]:
        """
        Parse a chunk from run() into a structured event dict.

        Chunk formats from run():
        - "\n[工具调用] tool_name {...args_json}\n"
        - "结果: display_result\n\n"
        - "\n[系统] message\n\n"
        - "\n[错误] message"
        - "\n[系统错误] ExcType: msg"
        - "\n[深度推理模式] message"
        - plain text (LLM response)
        """
        if not chunk:
            return None

        # Tool call: "\n[工具调用] tool_name {...}\n"
        if chunk.startswith("\n[工具调用]") or chunk.startswith("[工具调用]"):
            rest = chunk.split("]", 1)[-1].strip()
            parts = rest.split(" ", 1)
            tool_name = parts[0] if parts else "unknown"
            args: dict = {}
            if len(parts) > 1:
                try:
                    args = json.loads(parts[1])
                except (json.JSONDecodeError, ValueError):
                    args = {}
            # Emit subagent_start event when delegate_task/delegate_tasks is called
            if tool_name in ("delegate_task", "delegate_tasks"):
                tasks = args.get("tasks") or ([args.get("task", "")] if args.get("task") else [])
                return {"type": "subagent_start", "task": args.get("task", ""), "tasks": tasks, "args": args}
            return {"type": "tool_call", "tool": tool_name, "args": args}

        # Tool result: "[工具结果] tool_name: display_result\n\n"
        if chunk.startswith("[工具结果]"):
            rest = chunk[len("[工具结果]"):].strip()
            colon_idx = rest.find(":")
            if colon_idx > 0:
                tool_name_r = rest[:colon_idx].strip()
                result_text = rest[colon_idx + 1:].strip()
            else:
                tool_name_r = ""
                result_text = rest
            ok = not result_text.startswith("Error")
            # Emit subagent_done event when delegate_task/delegate_tasks result arrives
            if tool_name_r in ("delegate_task", "delegate_tasks") or result_text.startswith("[SubAgent "):
                return {"type": "subagent_done", "result": result_text, "ok": ok}
            return {"type": "tool_result", "tool": tool_name_r, "result": result_text, "ok": ok}

        # Legacy format fallback: "结果: display_result\n\n"
        if chunk.startswith("结果:"):
            result_text = chunk[3:].strip()
            ok = not result_text.startswith("Error")
            if result_text.startswith("[SubAgent "):
                return {"type": "subagent_done", "result": result_text, "ok": ok}
            return {"type": "tool_result", "tool": "", "result": result_text, "ok": ok}

        # CC-style display label "● Read backend/..." — carry as tool_label hint
        if chunk.startswith("● "):
            return {"type": "tool_label", "content": chunk[2:].strip()}

        # System message: "\n[系统] ..."
        if chunk.startswith("\n[系统]") or chunk.startswith("[系统]"):
            content = chunk.replace("\n[系统]", "").replace("[系统]", "").strip()
            return {"type": "system", "content": content}

        # Error/system error
        if chunk.startswith("\n[错误]") or chunk.startswith("\n[系统错误]"):
            return {"type": "error", "content": chunk.strip()}

        # Deep reasoning mode indicator
        if chunk.startswith("\n[深度推理模式]"):
            return {"type": "system", "content": chunk.strip()}

        # Tool call failure (no args format)
        if chunk.startswith("\n[工具调用失败]"):
            return {"type": "error", "content": chunk.strip()}

        # Warning messages
        if chunk.startswith("\n[警告]"):
            return {"type": "system", "content": chunk.strip()}

        # Plain text (LLM response)
        return {"type": "text", "content": chunk}
