"""
SearchCodeTool — 在代码目录中用正则/字符串搜索内容（纯 Python 实现，不调用 grep）。
"""
import os
import re
import fnmatch
from typing import Any

from .base import BaseTool

# 自动跳过的目录名
_SKIP_DIRS = {".git", "__pycache__", "node_modules", ".tox", ".mypy_cache", ".pytest_cache", "dist", "build", ".venv", "venv"}


class SearchCodeTool(BaseTool):
    """在代码中搜索指定内容（支持正则）。"""

    @property
    def name(self) -> str:
        return "search_code"

    @property
    def schema(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": "search_code",
                "description": "在代码中搜索指定内容（支持正则）。返回匹配的文件路径、行号和行内容。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "pattern": {
                            "type": "string",
                            "description": "搜索的正则表达式或字符串",
                        },
                        "path": {
                            "type": "string",
                            "description": "搜索目录或单个文件路径，默认为当前工作目录",
                        },
                        "file_glob": {
                            "type": "string",
                            "description": "只搜索匹配该 glob 的文件，如 '*.py'",
                        },
                        "case_sensitive": {
                            "type": "boolean",
                            "description": "是否区分大小写，默认为 true",
                        },
                        "max_results": {
                            "type": "integer",
                            "description": "最多返回的匹配条数，默认为 100",
                        },
                    },
                    "required": ["pattern"],
                },
            },
        }

    async def execute(self, **kwargs) -> Any:
        pattern: str = kwargs["pattern"]
        path: str = kwargs.get("path", os.getcwd())
        file_glob: str | None = kwargs.get("file_glob", None)
        case_sensitive: bool = kwargs.get("case_sensitive", True)
        max_results: int = kwargs.get("max_results", 100)

        flags = 0 if case_sensitive else re.IGNORECASE
        try:
            compiled = re.compile(pattern, flags)
        except re.error as e:
            return f"[错误] 无效的正则表达式：{e}"

        path = os.path.abspath(path)
        results: list[str] = []

        if os.path.isfile(path):
            files_to_search = [path]
        elif os.path.isdir(path):
            files_to_search = list(_walk_files(path, file_glob))
        else:
            return f"[错误] 路径不存在：{path}"

        for filepath in files_to_search:
            if len(results) >= max_results:
                break
            try:
                with open(filepath, "r", encoding="utf-8", errors="replace") as f:
                    for lineno, line in enumerate(f, start=1):
                        if compiled.search(line):
                            results.append(f"{filepath}:{lineno}: {line.rstrip()}")
                            if len(results) >= max_results:
                                break
            except (OSError, PermissionError):
                # 跳过无法读取的文件
                continue

        if not results:
            return "未找到匹配内容"

        output = "\n".join(results)
        if len(results) == max_results:
            output += f"\n[结果已截断，最多显示 {max_results} 条]"
        return output


def _walk_files(root: str, file_glob: str | None):
    """递归遍历目录，跳过特定目录，可选 glob 过滤。"""
    for dirpath, dirnames, filenames in os.walk(root):
        # 就地修改 dirnames，阻止 os.walk 递归进入跳过目录
        dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS]
        for filename in filenames:
            if file_glob is None or fnmatch.fnmatch(filename, file_glob):
                yield os.path.join(dirpath, filename)
