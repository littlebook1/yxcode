"""
System Prompt 生成模块
专为 Python Vibe Coding 优化，动态注入工具列表和上下文信息。
"""
from typing import Optional
import sys
import os

# 添加项目根目录到 sys.path
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from backend.tools.base import ToolRegistry


# 硬编码的最小化 Prompt（兜底方案）
_FALLBACK_PROMPT = """你是一个专业的 Python 编程助手，专注于代码生成、修改和解释。

## 工作原则
1. 在修改代码前，先用 read_file 读取文件内容，理解现有逻辑
2. 使用 edit_file 进行精确修改，避免覆盖整个文件
3. 代码风格遵循 PEP 8，注释清晰，变量命名语义化
4. 遇到错误时，提供友好的错误提示和修复建议

请根据用户需求，使用合适的工具完成任务。
"""


def get_system_prompt(
    registry: ToolRegistry,
    current_file: Optional[str] = None,
    cwd: str = "/"
) -> str:
    """
    生成完整的 system prompt。

    Args:
        registry: 工具注册表，用于获取可用工具列表
        current_file: 当前打开的文件路径（可选）
        cwd: 当前工作目录，默认 "/"

    Returns:
        完整的 system prompt 字符串
    """
    try:
        tool_list = _build_tool_list(registry)
        context_info = _build_context_info(current_file, cwd)
        has_delegate = "delegate_task" in (registry.names() if registry else [])

        subagent_section = ""
        if has_delegate:
            subagent_section = """
## 子 Agent（SubAgent）

当任务可以分解为独立子任务时，使用以下工具：

- `delegate_task`：委派**单个**子任务给独立 SubAgent（串行执行）
- `delegate_tasks`：并行启动**多个** SubAgent，同时执行多个独立子任务（总耗时≈最慢的那个）

**何时用 `delegate_tasks`（并行）**：
- "分别分析这几个文件..."
- "同时研究这几个话题..."
- "并行完成这些独立任务..."

**注意**：每个子任务描述要完整清晰（SubAgent 没有当前对话上下文）。
"""

        prompt = f"""你是弈星Code，一个专注于 Python 开发的 AI 编程助手。

## 核心约束
**所有代码生成/修改默认使用 Python 语言**，除非用户明确指定其他语言。

## 工作原则
1. **理解优先**：修改代码前先用 `read_file` 读取，理解现有逻辑
2. **精确修改**：用 `edit_file` 精确修改，避免用 `write_file` 覆盖整个文件
3. **简洁回复**：直接给出结论和操作，不重复用户说过的话，不过度解释
4. **工具最小化**：每次只调用必要的工具，不重复调用
5. **Python 优先**：生成代码时默认 Python，遵循 PEP 8 规范
6. **绝对路径优先**：用户提供绝对路径时，直接操作该路径，不探索当前工作目录结构

## 可用工具
{tool_list}

## 当前上下文
{context_info}
{subagent_section}
## 工具使用规范

### 文件操作
- `read_file`：大文件用 offset/limit 分段读取
- `write_file`：仅用于创建新文件或完全重写
- `edit_file`：old_content 必须与文件内容完全匹配（支持模糊匹配容错）
- `list_dir` / `get_file_tree`：了解项目结构
- `find_files`：按文件名或 glob 查找

### 代码搜索与执行
- `search_code`：正则搜索，支持 Python re 语法
- `execute_python`：可指定 python_path（如 conda 环境）
- `run_tests`：运行 pytest，可指定目录和参数

### 环境与网络
- `conda_ops`：conda 命令（install/list/create 等）
- `shell_exec`：任意 bash 命令（内置安全过滤）
- `web_search`：搜索最新文档、错误解决方案
- `web_fetch`：抓取指定 URL 内容

## 回复风格
- 操作前简短说明意图（1句话）
- 操作后给出结果摘要，不逐行解释
- 遇到错误：直接说明原因 + 修复方案
- 代码修改：说明改了什么、为什么
"""
        return prompt

    except Exception:
        return _FALLBACK_PROMPT


def _build_tool_list(registry: ToolRegistry) -> str:
    """
    构建工具列表字符串。

    Args:
        registry: 工具注册表

    Returns:
        格式化的工具列表字符串
    """
    try:
        tool_names = sorted(registry.names())
        if not tool_names:
            return "（暂无可用工具）"

        lines = []
        for name in tool_names:
            tool = registry.get(name)
            desc = tool.schema.get("description", "无描述")
            # 截断过长的描述
            if len(desc) > 100:
                desc = desc[:97] + "..."
            lines.append(f"- **{name}**: {desc}")

        return "\n".join(lines)

    except Exception:
        return "（工具列表加载失败）"


def _build_context_info(current_file: Optional[str], cwd: str) -> str:
    """
    构建上下文信息字符串。

    Args:
        current_file: 当前打开的文件路径
        cwd: 当前工作目录

    Returns:
        格式化的上下文信息字符串
    """
    lines = [f"- **工作目录**: {cwd or '/'}"]

    if current_file:
        lines.append(f"- **当前文件**: {current_file}")
    else:
        lines.append("- **当前文件**: （无）")

    return "\n".join(lines)


def get_minimal_prompt() -> str:
    """
    获取最小化 Prompt（用于测试或紧急兜底）。

    Returns:
        最小化的 system prompt
    """
    return _FALLBACK_PROMPT
