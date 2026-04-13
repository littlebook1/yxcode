"""
ExecutePythonTool — 在指定 Python 环境中执行代码片段或脚本文件。
RunTestsTool     — 在指定目录运行 pytest。
"""
import asyncio
import os
import sys
import tempfile
from typing import Any

from .base import BaseTool

_DEFAULT_PYTHON = sys.executable  # 当前解释器，作为 fallback


class ExecutePythonTool(BaseTool):
    """在指定 Python 环境中执行代码或脚本文件。"""

    @property
    def name(self) -> str:
        return "execute_python"

    @property
    def schema(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": "execute_python",
                "description": "在指定 Python 环境中执行代码或脚本文件。返回标准输出和错误输出。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "code": {
                            "type": "string",
                            "description": "要执行的 Python 代码字符串（与 file 二选一）",
                        },
                        "file": {
                            "type": "string",
                            "description": "要执行的 .py 文件路径（与 code 二选一）",
                        },
                        "python_path": {
                            "type": "string",
                            "description": "Python 解释器路径，默认使用系统 python3",
                        },
                        "working_dir": {
                            "type": "string",
                            "description": "工作目录，默认为当前目录",
                        },
                        "timeout": {
                            "type": "integer",
                            "description": "超时秒数，默认为 30",
                        },
                    },
                    "required": [],
                },
            },
        }

    async def execute(self, **kwargs) -> Any:
        code: str | None = kwargs.get("code")
        file: str | None = kwargs.get("file")
        python_path: str = kwargs.get("python_path") or _DEFAULT_PYTHON
        working_dir: str | None = kwargs.get("working_dir")
        timeout: int = int(kwargs.get("timeout", 30))

        if not code and not file:
            return "[错误] 必须提供 code 或 file 参数之一"
        if code and file:
            return "[错误] code 和 file 参数只能二选一"

        tmp_file: str | None = None

        try:
            if code:
                # 写入临时文件
                fd, tmp_file = tempfile.mkstemp(suffix=".py")
                os.close(fd)
                with open(tmp_file, "w", encoding="utf-8") as f:
                    f.write(code)
                script_path = tmp_file
            else:
                script_path = os.path.abspath(file)
                if not os.path.isfile(script_path):
                    return f"[错误] 文件不存在：{script_path}"

            cmd = [python_path, script_path]
            cwd = working_dir if working_dir else os.getcwd()

            return await _run_subprocess(cmd, cwd=cwd, timeout=timeout)

        finally:
            if tmp_file and os.path.exists(tmp_file):
                try:
                    os.unlink(tmp_file)
                except OSError:
                    pass


class RunTestsTool(BaseTool):
    """运行 pytest 测试。"""

    @property
    def name(self) -> str:
        return "run_tests"

    @property
    def schema(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": "run_tests",
                "description": "运行 pytest 测试。返回测试结果摘要，包含通过/失败/错误数量。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {
                            "type": "string",
                            "description": "测试目录或测试文件路径，默认为当前目录",
                        },
                        "python_path": {
                            "type": "string",
                            "description": "Python 解释器路径，用于确定 pytest 所在环境",
                        },
                        "args": {
                            "type": "string",
                            "description": "额外的 pytest 参数字符串，如 '-v -k test_login'",
                        },
                        "timeout": {
                            "type": "integer",
                            "description": "超时秒数，默认为 120",
                        },
                    },
                    "required": [],
                },
            },
        }

    async def execute(self, **kwargs) -> Any:
        path: str | None = kwargs.get("path")
        python_path: str = kwargs.get("python_path") or _DEFAULT_PYTHON
        extra_args: str | None = kwargs.get("args")
        timeout: int = int(kwargs.get("timeout", 120))

        cmd = [python_path, "-m", "pytest"]
        if path:
            cmd.append(os.path.abspath(path))
        if extra_args:
            # 简单 split；如果有引号包裹的参数可进一步改为 shlex.split
            import shlex
            cmd.extend(shlex.split(extra_args))

        cwd = os.path.dirname(os.path.abspath(path)) if path and os.path.isfile(path) else os.getcwd()

        return await _run_subprocess(cmd, cwd=cwd, timeout=timeout)


# ---------------------------------------------------------------------------
# 内部辅助
# ---------------------------------------------------------------------------

async def _run_subprocess(cmd: list[str], *, cwd: str, timeout: int) -> str:
    """运行子进程，捕获 stdout + stderr，处理超时。"""
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=cwd,
        )
    except FileNotFoundError as e:
        return f"[错误] 找不到可执行文件：{e}"
    except Exception as e:
        return f"[错误] 启动进程失败：{e}"

    try:
        stdout_bytes, stderr_bytes = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        try:
            proc.kill()
            await proc.communicate()
        except Exception:
            pass
        return f"[错误] 执行超时（{timeout}s），进程已终止"

    stdout = stdout_bytes.decode("utf-8", errors="replace")
    stderr = stderr_bytes.decode("utf-8", errors="replace")

    result = stdout
    if stderr.strip():
        result = result + f"\n[stderr]: {stderr}" if result.strip() else f"[stderr]: {stderr}"
    if not result.strip():
        result = "(无输出)"

    return result
