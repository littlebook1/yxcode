"""
CondaOpsTool — 执行 conda 环境管理命令。
自动处理 conda activate 在 subprocess 中不生效的问题，
使用 conda run -n {env_name} 代替。
"""
import asyncio
import os
import shutil
from typing import Any, Optional

from .base import BaseTool

# 不支持 conda run 的命令（这类命令是环境管理本身，不针对某个环境执行）
_NO_CONDA_RUN_PREFIXES = (
    "env list",
    "env export",
    "env create",
    "env remove",
    "env update",
    "info",
    "create",
    "remove",
    "config",
    "search",
    "clean",
    "init",
    "update --all",
)


def _find_conda() -> str:
    """按优先级查找 conda 可执行文件路径。"""
    candidates = [
        "conda",
        os.path.expanduser("~/anaconda3/bin/conda"),
        os.path.expanduser("~/miniconda3/bin/conda"),
        "/work/yxzhang26_private/anaconda3/bin/conda",
    ]
    for candidate in candidates:
        found = shutil.which(candidate) or (
            os.path.isfile(candidate) and os.access(candidate, os.X_OK) and candidate
        )
        if found:
            return found
    # 最后兜底，直接返回 conda，让系统去找
    return "conda"


def _needs_conda_run(command: str) -> bool:
    """判断该 conda 子命令是否可以包装在 conda run 里执行。"""
    cmd_stripped = command.strip().lower()
    for prefix in _NO_CONDA_RUN_PREFIXES:
        if cmd_stripped.startswith(prefix):
            return False
    return True


def _inject_noninteractive(command: str) -> str:
    """对 conda install 命令自动追加 -y（非交互模式）。"""
    stripped = command.strip()
    if stripped.startswith("install") and "-y" not in stripped.split():
        return stripped + " -y"
    return stripped


class CondaOpsTool(BaseTool):
    """执行 conda 环境管理命令。"""

    def __init__(self):
        self._conda_bin: Optional[str] = None

    def _get_conda(self) -> str:
        if self._conda_bin is None:
            self._conda_bin = _find_conda()
        return self._conda_bin

    @property
    def name(self) -> str:
        return "conda_ops"

    @property
    def schema(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": "conda_ops",
                "description": "执行 conda 环境管理命令。自动处理环境激活问题，支持所有 conda 子命令。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "command": {
                            "type": "string",
                            "description": (
                                "conda 子命令，如 \"list\", \"install numpy\", "
                                "\"env list\", \"create -n myenv python=3.11\""
                            ),
                        },
                        "env_name": {
                            "type": "string",
                            "description": (
                                "目标 conda 环境名称。若指定，在该环境内执行命令 "
                                "（使用 conda run -n {env_name}）"
                            ),
                        },
                        "timeout": {
                            "type": "integer",
                            "description": "超时秒数，默认120秒",
                            "default": 120,
                        },
                    },
                    "required": ["command"],
                },
            },
        }

    async def execute(
        self,
        command: str,
        env_name: Optional[str] = None,
        timeout: int = 120,
    ) -> Any:
        conda_bin = self._get_conda()
        command = _inject_noninteractive(command)

        # 构造完整命令参数列表
        if env_name and _needs_conda_run(command):
            # 使用 conda run -n {env_name} conda {command}
            cmd_parts = [conda_bin, "run", "-n", env_name, "conda"] + command.split()
        else:
            # 直接执行 conda {command}
            cmd_parts = [conda_bin] + command.split()

        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd_parts,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )

            try:
                stdout_bytes, stderr_bytes = await asyncio.wait_for(
                    proc.communicate(), timeout=timeout
                )
            except asyncio.TimeoutError:
                proc.kill()
                await proc.communicate()
                return (
                    f"[timeout]: conda 命令在 {timeout} 秒内未完成，已强制终止。\n"
                    f"命令: conda {command}"
                )

        except Exception as e:
            return f"[error]: 启动 conda 命令失败: {e}"

        stdout = stdout_bytes.decode("utf-8", errors="replace").rstrip("\n")
        stderr = stderr_bytes.decode("utf-8", errors="replace").rstrip("\n")

        result = stdout
        if stderr:
            # conda 很多正常输出也走 stderr（如进度条），追加展示
            result += f"\n[stderr]: {stderr}"

        return result
