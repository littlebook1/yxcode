"""
ShellExecTool — 在服务器上执行任意 bash 命令。
支持管道、重定向等 shell 特性。内置安全过滤和输出截断。
"""
import asyncio
import os
import re
import sys
from typing import Any, Optional

from .base import BaseTool

# 危险命令 deny 模式（参考 nanobot ExecTool）
_DENY_PATTERNS = [
    r"\brm\s+-[rf]{1,2}\b",           # rm -r, rm -rf, rm -fr
    r"\bdel\s+/[fq]\b",               # del /f, del /q (Windows)
    r"\brmdir\s+/s\b",                # rmdir /s (Windows)
    r"(?:^|[;&|]\s*)format\b",        # format 磁盘
    r"\b(mkfs|diskpart)\b",           # 磁盘格式化
    r"\bdd\s+if=",                    # dd
    r">\s*/dev/sd",                   # 写入磁盘设备
    r"\b(shutdown|reboot|poweroff)\b",# 系统关机/重启
    r":\(\)\s*\{.*\};\s*:",           # fork bomb
]

# 最大输出字符数（head+tail 截断）
_MAX_OUTPUT = 10_000

# 最大超时上限
_MAX_TIMEOUT = 600


class ShellExecTool(BaseTool):
    """在远程服务器上执行任意 bash 命令。"""

    @property
    def name(self) -> str:
        return "shell_exec"

    @property
    def schema(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": "shell_exec",
                "description": "执行任意 bash 命令。支持管道、重定向等 shell 特性。返回标准输出和错误输出。危险命令（rm -rf、shutdown 等）会被自动拦截。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "command": {
                            "type": "string",
                            "description": "要执行的 bash 命令，支持管道、重定向等 shell 特性",
                        },
                        "working_dir": {
                            "type": "string",
                            "description": "工作目录，默认为当前目录",
                        },
                        "timeout": {
                            "type": "integer",
                            "description": "超时秒数，默认60秒，最大600秒",
                            "default": 60,
                        },
                        "env": {
                            "type": "object",
                            "description": "额外的环境变量（key-value 字典）",
                            "additionalProperties": {"type": "string"},
                        },
                    },
                    "required": ["command"],
                },
            },
        }

    def _guard(self, command: str) -> Optional[str]:
        """安全检查，返回 None 表示通过，返回错误信息表示被拦截。"""
        lower = command.strip().lower()
        for pattern in _DENY_PATTERNS:
            if re.search(pattern, lower):
                return f"[blocked]: 命令被安全策略拦截（危险操作：{pattern}）\n命令: {command}"
        return None

    async def execute(
        self,
        command: str,
        working_dir: Optional[str] = None,
        timeout: int = 60,
        env: Optional[dict] = None,
        **kwargs,
    ) -> Any:
        # 安全过滤
        guard_err = self._guard(command)
        if guard_err:
            return guard_err

        # 限制超时上限
        effective_timeout = min(int(timeout), _MAX_TIMEOUT)

        # 构建环境变量
        exec_env = os.environ.copy()
        if env:
            exec_env.update({str(k): str(v) for k, v in env.items()})

        cwd = working_dir if working_dir else None

        try:
            proc = await asyncio.create_subprocess_shell(
                command,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=cwd,
                env=exec_env,
            )

            try:
                stdout_bytes, stderr_bytes = await asyncio.wait_for(
                    proc.communicate(), timeout=effective_timeout
                )
            except asyncio.TimeoutError:
                proc.kill()
                try:
                    await asyncio.wait_for(proc.wait(), timeout=5.0)
                except asyncio.TimeoutError:
                    pass
                return f"[timeout]: 命令在 {effective_timeout} 秒内未完成，已强制终止。\n命令: {command}"

        except Exception as e:
            return f"[error]: 启动命令失败: {e}"

        stdout = stdout_bytes.decode("utf-8", errors="replace")
        stderr = stderr_bytes.decode("utf-8", errors="replace")
        returncode = proc.returncode

        parts = []
        if stdout:
            parts.append(stdout.rstrip("\n"))
        if stderr.strip():
            parts.append(f"[stderr]: {stderr.rstrip(chr(10))}")
        if returncode != 0:
            parts.append(f"[exit code: {returncode}]")

        result = "\n".join(parts) if parts else "(no output)"

        # Head + tail 截断，保留头尾
        if len(result) > _MAX_OUTPUT:
            half = _MAX_OUTPUT // 2
            result = (
                result[:half]
                + f"\n\n... ({len(result) - _MAX_OUTPUT:,} 字符已截断) ...\n\n"
                + result[-half:]
            )

        return result
