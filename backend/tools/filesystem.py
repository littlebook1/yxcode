"""
文件系统工具集
包含：read_file, write_file, edit_file, list_dir, find_files, get_file_tree
"""
import difflib
import fnmatch
import os
from pathlib import Path
from typing import Any, Optional

import aiofiles

from .base import BaseTool

# 跳过的目录
_SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv"}

# 默认单次最多读取行数
_DEFAULT_LIMIT = 2000

# 单次读取字符数上限（128K）
_MAX_CHARS = 128_000


class ReadFileTool(BaseTool):
    @property
    def name(self) -> str:
        return "read_file"

    @property
    def schema(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": "read_file",
                "description": (
                    "读取文件内容，返回带行号的格式（'42| line content'）。"
                    "支持 offset/limit 分段读取大文件。"
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {
                            "type": "string",
                            "description": "文件绝对路径或相对路径",
                        },
                        "offset": {
                            "type": "integer",
                            "description": "起始行号（从1开始），默认1",
                        },
                        "limit": {
                            "type": "integer",
                            "description": f"最多读取行数，默认 {_DEFAULT_LIMIT}",
                        },
                    },
                    "required": ["path"],
                },
            },
        }

    async def execute(self, **kwargs) -> str:
        path: str = kwargs["path"]
        offset: int = int(kwargs.get("offset") or 1)
        limit: Optional[int] = kwargs.get("limit")
        if limit is not None:
            limit = int(limit)

        file_path = Path(path)
        if not file_path.exists():
            return f"错误：文件不存在 — {path}"
        if not file_path.is_file():
            return f"错误：路径不是文件 — {path}"

        try:
            async with aiofiles.open(file_path, "r", encoding="utf-8", errors="replace") as f:
                all_lines = await f.readlines()
        except Exception as e:
            return f"错误：无法读取文件 — {e}"

        total = len(all_lines)

        if offset < 1:
            offset = 1
        if offset > total:
            return f"错误：offset {offset} 超过文件总行数 {total}"

        start = offset - 1
        end = min(start + (limit or _DEFAULT_LIMIT), total)

        numbered = [
            f"{start + i + 1}| {line.rstrip(chr(10))}"
            for i, line in enumerate(all_lines[start:end])
        ]
        result = "\n".join(numbered)

        # 超长时截断
        if len(result) > _MAX_CHARS:
            trimmed, chars = [], 0
            for line in numbered:
                chars += len(line) + 1
                if chars > _MAX_CHARS:
                    break
                trimmed.append(line)
            end = start + len(trimmed)
            result = "\n".join(trimmed)

        if end < total:
            result += f"\n\n（显示第 {offset}–{end} 行，共 {total} 行。使用 offset={end + 1} 继续读取。）"
        else:
            result += f"\n\n（文件结尾，共 {total} 行）"

        return result


class WriteFileTool(BaseTool):
    @property
    def name(self) -> str:
        return "write_file"

    @property
    def schema(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": "write_file",
                "description": "覆盖写入文件内容，自动创建父目录。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {
                            "type": "string",
                            "description": "文件绝对路径或相对路径",
                        },
                        "content": {
                            "type": "string",
                            "description": "要写入的文件内容",
                        },
                    },
                    "required": ["path", "content"],
                },
            },
        }

    async def execute(self, **kwargs) -> str:
        path: str = kwargs["path"]
        content: str = kwargs["content"]

        file_path = Path(path)
        try:
            file_path.parent.mkdir(parents=True, exist_ok=True)
        except Exception as e:
            return f"错误：无法创建目录 — {e}"

        try:
            async with aiofiles.open(file_path, "w", encoding="utf-8") as f:
                await f.write(content)
        except Exception as e:
            return f"错误：写入失败 — {e}"

        line_count = content.count("\n") + (1 if content and not content.endswith("\n") else 0)
        return f"写入成功：{path}，共 {line_count} 行"


def _find_match(content: str, old_str: str) -> tuple[Optional[str], int]:
    """在 content 中查找 old_str：先精确匹配，再按行 strip 滑窗模糊匹配。

    返回 (matched_fragment, count)，找不到时返回 (None, 0)。
    """
    # 1. 精确匹配
    if old_str in content:
        return old_str, content.count(old_str)

    # 2. 按行 strip 滑窗匹配（容忍首尾空白差异）
    old_lines = old_str.splitlines()
    if not old_lines:
        return None, 0
    stripped_old = [l.strip() for l in old_lines]
    content_lines = content.splitlines()

    candidates = []
    for i in range(len(content_lines) - len(stripped_old) + 1):
        window = content_lines[i: i + len(stripped_old)]
        if [l.strip() for l in window] == stripped_old:
            candidates.append("\n".join(window))

    if candidates:
        return candidates[0], len(candidates)
    return None, 0


def _not_found_msg(old_str: str, content: str, path: str) -> str:
    """找不到时，用 difflib 找最相似片段，给出诊断信息。"""
    lines = content.splitlines(keepends=True)
    old_lines = old_str.splitlines(keepends=True)
    window = len(old_lines)

    best_ratio, best_start = 0.0, 0
    for i in range(max(1, len(lines) - window + 1)):
        ratio = difflib.SequenceMatcher(None, old_lines, lines[i: i + window]).ratio()
        if ratio > best_ratio:
            best_ratio, best_start = ratio, i

    if best_ratio > 0.5:
        diff = "\n".join(difflib.unified_diff(
            old_lines,
            lines[best_start: best_start + window],
            fromfile="old_str（提供的）",
            tofile=f"{path}（实际，第 {best_start + 1} 行）",
            lineterm="",
        ))
        return (
            f"错误：在 {path} 中未找到 old_str。\n"
            f"最相似片段（{best_ratio:.0%} 相似度）位于第 {best_start + 1} 行：\n{diff}"
        )
    return f"错误：在 {path} 中未找到 old_str，也未找到相似片段。请核对文件内容。"


class EditFileTool(BaseTool):
    @property
    def name(self) -> str:
        return "edit_file"

    @property
    def schema(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": "edit_file",
                "description": (
                    "将文件中 old_str 替换为 new_str。"
                    "支持轻微空白差异的模糊匹配。"
                    "old_str 默认必须唯一（设 replace_all=true 可替换全部）。"
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {
                            "type": "string",
                            "description": "文件绝对路径或相对路径",
                        },
                        "old_str": {
                            "type": "string",
                            "description": "要被替换的原始字符串",
                        },
                        "new_str": {
                            "type": "string",
                            "description": "替换后的新字符串",
                        },
                        "replace_all": {
                            "type": "boolean",
                            "description": "是否替换全部匹配，默认 false",
                        },
                    },
                    "required": ["path", "old_str", "new_str"],
                },
            },
        }

    async def execute(self, **kwargs) -> str:
        path: str = kwargs["path"]
        old_str: str = kwargs["old_str"]
        new_str: str = kwargs["new_str"]
        replace_all: bool = bool(kwargs.get("replace_all", False))

        file_path = Path(path)
        if not file_path.exists():
            return f"错误：文件不存在 — {path}"
        if not file_path.is_file():
            return f"错误：路径不是文件 — {path}"

        try:
            async with aiofiles.open(file_path, "r", encoding="utf-8", errors="replace") as f:
                content = await f.read()
        except Exception as e:
            return f"错误：无法读取文件 — {e}"

        # CRLF 归一化
        uses_crlf = "\r\n" in content
        content_norm = content.replace("\r\n", "\n")
        old_str_norm = old_str.replace("\r\n", "\n")

        match, count = _find_match(content_norm, old_str_norm)

        if match is None:
            return _not_found_msg(old_str, content_norm, path)

        if count > 1 and not replace_all:
            return (
                f"错误：old_str 在文件中出现了 {count} 次，"
                "请提供更多上下文以确保唯一性，或设 replace_all=true 替换全部。"
            )

        new_str_norm = new_str.replace("\r\n", "\n")
        if replace_all:
            new_content = content_norm.replace(match, new_str_norm)
        else:
            new_content = content_norm.replace(match, new_str_norm, 1)

        if uses_crlf:
            new_content = new_content.replace("\n", "\r\n")

        try:
            async with aiofiles.open(file_path, "w", encoding="utf-8") as f:
                await f.write(new_content)
        except Exception as e:
            return f"错误：写入失败 — {e}"

        idx = content_norm.index(match)
        line_num = content_norm[:idx].count("\n") + 1
        return f"编辑成功：替换了第 {line_num} 行附近的内容"


class ListDirTool(BaseTool):
    @property
    def name(self) -> str:
        return "list_dir"

    @property
    def schema(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": "list_dir",
                "description": "列出目录内容。支持递归列出（最多3层），自动跳过 .git、__pycache__ 等目录。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {
                            "type": "string",
                            "description": "目录路径",
                        },
                        "recursive": {
                            "type": "boolean",
                            "description": "是否递归列出（最多3层），默认 false",
                        },
                    },
                    "required": ["path"],
                },
            },
        }

    async def execute(self, **kwargs) -> str:
        path: str = kwargs["path"]
        recursive: bool = kwargs.get("recursive", False)

        dir_path = Path(path)
        if not dir_path.exists():
            return f"错误：路径不存在 — {path}"
        if not dir_path.is_dir():
            return f"错误：路径不是目录 — {path}"

        lines: list[str] = []

        if not recursive:
            try:
                entries = sorted(dir_path.iterdir(), key=lambda p: (p.is_file(), p.name))
            except PermissionError as e:
                return f"错误：无权限访问 — {e}"
            for entry in entries:
                if entry.is_dir():
                    lines.append(f"{entry.name}/")
                else:
                    lines.append(entry.name)
        else:
            self._collect_recursive(dir_path, lines, prefix="", depth=0, max_depth=3)

        if not lines:
            return "（空目录）"
        return "\n".join(lines)

    def _collect_recursive(
        self,
        dir_path: Path,
        lines: list[str],
        prefix: str,
        depth: int,
        max_depth: int,
    ) -> None:
        if depth >= max_depth:
            return
        try:
            entries = sorted(dir_path.iterdir(), key=lambda p: (p.is_file(), p.name))
        except PermissionError:
            return
        for entry in entries:
            if entry.is_dir() and entry.name in _SKIP_DIRS:
                continue
            if entry.is_dir():
                lines.append(f"{prefix}{entry.name}/")
                self._collect_recursive(entry, lines, prefix + "  ", depth + 1, max_depth)
            else:
                lines.append(f"{prefix}{entry.name}")


class FindFilesTool(BaseTool):
    @property
    def name(self) -> str:
        return "find_files"

    @property
    def schema(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": "find_files",
                "description": "在指定目录下递归查找匹配 glob pattern 的文件（如 *.py、config*）。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "pattern": {
                            "type": "string",
                            "description": "glob 模式，如 *.py、config*",
                        },
                        "path": {
                            "type": "string",
                            "description": "搜索起始目录，默认当前目录",
                        },
                        "max_results": {
                            "type": "integer",
                            "description": "最多返回结果数，默认 50",
                        },
                    },
                    "required": ["pattern"],
                },
            },
        }

    async def execute(self, **kwargs) -> str:
        pattern: str = kwargs["pattern"]
        path: str = kwargs.get("path", ".")
        max_results: int = int(kwargs.get("max_results") or 50)

        base_path = Path(path)
        if not base_path.exists():
            return f"错误：路径不存在 — {path}"
        if not base_path.is_dir():
            return f"错误：路径不是目录 — {path}"

        results: list[str] = []

        def _walk(current: Path) -> None:
            if len(results) >= max_results:
                return
            try:
                entries = sorted(current.iterdir(), key=lambda p: (p.is_file(), p.name))
            except PermissionError:
                return
            for entry in entries:
                if len(results) >= max_results:
                    return
                if entry.is_dir():
                    if entry.name in _SKIP_DIRS:
                        continue
                    _walk(entry)
                else:
                    if fnmatch.fnmatch(entry.name, pattern):
                        results.append(str(entry.resolve()))

        _walk(base_path)

        if not results:
            return f"未找到匹配 '{pattern}' 的文件（搜索路径：{path}）"
        header = f"找到 {len(results)} 个匹配文件：\n"
        return header + "\n".join(results)


class GetFileTreeTool(BaseTool):
    @property
    def name(self) -> str:
        return "get_file_tree"

    @property
    def schema(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": "get_file_tree",
                "description": "返回目录的树形结构（类似 tree 命令），自动跳过 .git、__pycache__ 等。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {
                            "type": "string",
                            "description": "目录路径",
                        },
                        "max_depth": {
                            "type": "integer",
                            "description": "最大递归深度，默认 3",
                        },
                        "show_hidden": {
                            "type": "boolean",
                            "description": "是否显示隐藏文件（以 . 开头），默认 false",
                        },
                    },
                    "required": ["path"],
                },
            },
        }

    async def execute(self, **kwargs) -> str:
        path: str = kwargs["path"]
        max_depth: int = int(kwargs.get("max_depth") or 3)
        show_hidden: bool = bool(kwargs.get("show_hidden", False))

        base_path = Path(path)
        if not base_path.exists():
            return f"错误：路径不存在 — {path}"
        if not base_path.is_dir():
            return f"错误：路径不是目录 — {path}"

        lines: list[str] = [str(base_path.resolve())]
        self._build_tree(base_path, lines, prefix="", depth=0, max_depth=max_depth, show_hidden=show_hidden)
        return "\n".join(lines)

    def _build_tree(
        self,
        dir_path: Path,
        lines: list[str],
        prefix: str,
        depth: int,
        max_depth: int,
        show_hidden: bool,
    ) -> None:
        if depth >= max_depth:
            return
        try:
            entries = sorted(dir_path.iterdir(), key=lambda p: (p.is_file(), p.name))
        except PermissionError:
            return

        filtered = []
        for entry in entries:
            if entry.name in _SKIP_DIRS:
                continue
            if not show_hidden and entry.name.startswith("."):
                continue
            filtered.append(entry)

        for i, entry in enumerate(filtered):
            is_last = i == len(filtered) - 1
            connector = "└── " if is_last else "├── "
            display = entry.name + ("/" if entry.is_dir() else "")
            lines.append(f"{prefix}{connector}{display}")

            if entry.is_dir():
                extension = "    " if is_last else "│   "
                self._build_tree(
                    entry,
                    lines,
                    prefix + extension,
                    depth + 1,
                    max_depth,
                    show_hidden,
                )
