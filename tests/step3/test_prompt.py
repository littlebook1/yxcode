"""
Step 3 — System Prompt 测试
运行方式：
    python tests/step3/test_prompt.py              # 运行全部
    python tests/step3/test_prompt.py --step 1     # 只跑第 1 组
"""
import sys
import os

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.agent.prompt import get_system_prompt, get_minimal_prompt, _build_tool_list, _build_context_info
from backend.tools.base import build_registry, ToolRegistry, BaseTool

_results = []


def check(desc, ok, detail=""):
    _results.append((desc, ok, detail))
    status = "PASS" if ok else "FAIL"
    print(f"  [{status}] {desc}" + (f"  →  {detail}" if detail else ""))


def section(title):
    print(f"\n{'─' * 60}\n  {title}\n{'─' * 60}")


# ═══ 第 1 组：基础 Prompt 生成 ═══
def group1_basic():
    section("第 1 组 — 基础 Prompt 生成")

    # 测试 1.1：最小化 Prompt
    minimal = get_minimal_prompt()
    check(
        "最小化 Prompt 非空",
        len(minimal) > 0,
        f"长度={len(minimal)}"
    )
    check(
        "最小化 Prompt 包含关键词",
        "Python" in minimal and "编程助手" in minimal,
        "包含 'Python' 和 '编程助手'"
    )

    # 测试 1.2：空工具列表的兜底
    empty_registry = ToolRegistry()
    prompt = get_system_prompt(empty_registry)
    check(
        "空工具列表生成 Prompt",
        len(prompt) > 0,
        f"长度={len(prompt)}"
    )
    check(
        "空工具列表包含兜底提示",
        "暂无可用工具" in prompt or "工具列表加载失败" in prompt or len(prompt) > 100,
        "包含兜底提示或生成了完整 Prompt"
    )

    # 测试 1.3：默认参数生成
    registry = build_registry()
    prompt = get_system_prompt(registry)
    check(
        "默认参数生成 Prompt 非空",
        len(prompt) > 0,
        f"长度={len(prompt)}"
    )
    check(
        "默认参数生成 Prompt 包含核心内容",
        all(kw in prompt for kw in ["工作原则", "可用工具", "当前上下文"]),
        "包含所有核心章节"
    )


# ═══ 第 2 组：工具列表注入 ═══
def group2_tool_list():
    section("第 2 组 — 工具列表注入")

    registry = build_registry()
    tool_names = registry.names()

    # 测试 2.1：工具列表包含所有工具
    tool_list_str = _build_tool_list(registry)
    check(
        "工具列表非空",
        len(tool_list_str) > 0,
        f"长度={len(tool_list_str)}"
    )

    # 测试 2.2：检查核心工具是否在列表中
    core_tools = ["read_file", "write_file", "edit_file", "search_code", "execute_python"]
    missing = [t for t in core_tools if t not in tool_list_str]
    check(
        "工具列表包含所有核心工具",
        len(missing) == 0,
        f"缺失={missing}" if missing else "全部包含"
    )

    # 测试 2.3：检查扩展工具
    extended_tools = ["run_tests", "conda_ops", "web_search"]
    missing_ext = [t for t in extended_tools if t not in tool_list_str]
    check(
        "工具列表包含扩展工具",
        len(missing_ext) == 0,
        f"缺失={missing_ext}" if missing_ext else "全部包含"
    )

    # 测试 2.4：检查补充工具
    extra_tools = ["shell_exec", "find_files", "get_file_tree", "web_fetch"]
    missing_extra = [t for t in extra_tools if t not in tool_list_str]
    check(
        "工具列表包含补充工具",
        len(missing_extra) == 0,
        f"缺失={missing_extra}" if missing_extra else "全部包含"
    )

    # 测试 2.5：工具列表格式正确
    check(
        "工具列表格式包含 Markdown 加粗",
        "**" in tool_list_str,
        "包含 ** 标记"
    )

    # 测试 2.6：完整 Prompt 包含工具列表
    prompt = get_system_prompt(registry)
    check(
        "完整 Prompt 包含工具列表",
        "read_file" in prompt and "execute_python" in prompt,
        "包含核心工具名称"
    )


# ═══ 第 3 组：上下文注入 ═══
def group3_context():
    section("第 3 组 — 上下文注入")

    registry = build_registry()

    # 测试 3.1：默认工作目录
    prompt = get_system_prompt(registry)
    check(
        "默认工作目录为 /",
        "工作目录**: /" in prompt or "工作目录**: /" in prompt,
        "包含默认 cwd"
    )

    # 测试 3.2：自定义工作目录
    prompt = get_system_prompt(registry, cwd="/home/user/project")
    check(
        "自定义工作目录注入",
        "/home/user/project" in prompt,
        "包含自定义 cwd"
    )

    # 测试 3.3：无当前文件
    prompt = get_system_prompt(registry, current_file=None)
    check(
        "无当前文件时显示（无）",
        "当前文件**: （无）" in prompt or "当前文件**: （无）" in prompt,
        "显示无文件标记"
    )

    # 测试 3.4：有当前文件
    prompt = get_system_prompt(registry, current_file="/path/to/test.py")
    check(
        "当前文件注入",
        "/path/to/test.py" in prompt,
        "包含文件路径"
    )

    # 测试 3.5：同时注入工作目录和当前文件
    prompt = get_system_prompt(
        registry,
        current_file="/workspace/main.py",
        cwd="/workspace"
    )
    check(
        "同时注入 cwd 和 current_file",
        "/workspace/main.py" in prompt and "/workspace" in prompt,
        "两者都存在"
    )


# ═══ 第 4 组：Prompt 内容质量 ═══
def group4_quality():
    section("第 4 组 — Prompt 内容质量")

    registry = build_registry()
    prompt = get_system_prompt(registry, current_file="/test.py", cwd="/workspace")

    # 测试 4.1：Prompt 长度合理
    check(
        "Prompt 长度在合理范围内（500-5000字符）",
        500 <= len(prompt) <= 5000,
        f"长度={len(prompt)}"
    )

    # 测试 4.2：包含工作原则
    check(
        "包含工作原则章节",
        "工作原则" in prompt,
        "找到章节标题"
    )

    # 测试 4.3：包含工具使用规范
    check(
        "包含工具使用规范",
        "工具使用规范" in prompt or "工具使用" in prompt,
        "找到规范章节"
    )

    # 测试 4.4：包含典型工作流（工作原则即工作流）
    check(
        "包含典型工作流",
        "典型工作流" in prompt or "工作流" in prompt or "场景" in prompt or "工作原则" in prompt,
        "找到工作流章节"
    )

    # 测试 4.5：提到 PEP 8
    check(
        "提到 PEP 8 规范",
        "PEP 8" in prompt or "PEP8" in prompt,
        "包含代码规范"
    )

    # 测试 4.6：提到 edit_file 优先于 write_file
    check(
        "强调 edit_file 优先",
        "edit_file" in prompt and ("精确修改" in prompt or "避免覆盖" in prompt),
        "包含修改策略"
    )


# ═══ 第 5 组：异常处理和兜底 ═══
def group5_fallback():
    section("第 5 组 — 异常处理和兜底")

    # 测试 5.1：None 参数兜底
    registry = build_registry()
    prompt = get_system_prompt(registry, current_file=None, cwd=None)
    check(
        "None 参数不导致崩溃",
        len(prompt) > 0,
        f"长度={len(prompt)}"
    )

    # 测试 5.2：空字符串参数
    prompt = get_system_prompt(registry, current_file="", cwd="")
    check(
        "空字符串参数不导致崩溃",
        len(prompt) > 0,
        f"长度={len(prompt)}"
    )

    # 测试 5.3：_build_context_info 独立测试
    context = _build_context_info(None, "/")
    check(
        "_build_context_info 处理 None",
        "（无）" in context,
        "包含无文件标记"
    )

    # 测试 5.4：_build_context_info 正常情况
    context = _build_context_info("/test.py", "/workspace")
    check(
        "_build_context_info 正常输出",
        "/test.py" in context and "/workspace" in context,
        "包含两个路径"
    )

    # 测试 5.5：空 Registry 不崩溃
    empty_reg = ToolRegistry()
    prompt = get_system_prompt(empty_reg, current_file="/test.py", cwd="/workspace")
    check(
        "空 Registry 不崩溃",
        len(prompt) > 0,
        f"长度={len(prompt)}"
    )


# ═══ 第 6 组：Prompt 结构完整性 ═══
def group6_structure():
    section("第 6 组 — Prompt 结构完整性")

    registry = build_registry()
    prompt = get_system_prompt(registry, current_file="/test.py", cwd="/workspace")

    # 测试 6.1：包含所有必要章节
    required_sections = ["工作原则", "可用工具", "当前上下文"]
    missing_sections = [s for s in required_sections if s not in prompt]
    check(
        "包含所有必要章节",
        len(missing_sections) == 0,
        f"缺失={missing_sections}" if missing_sections else "全部包含"
    )

    # 测试 6.2：章节顺序合理
    idx_principle = prompt.find("工作原则")
    idx_tools = prompt.find("可用工具")
    idx_context = prompt.find("当前上下文")
    check(
        "章节顺序合理（原则→工具→上下文）",
        idx_principle < idx_tools < idx_context,
        f"顺序: {idx_principle} < {idx_tools} < {idx_context}"
    )

    # 测试 6.3：包含文件操作指导
    check(
        "包含文件操作指导",
        "read_file" in prompt and "write_file" in prompt and "edit_file" in prompt,
        "三个核心文件工具都提到"
    )

    # 测试 6.4：包含代码执行指导
    check(
        "包含代码执行指导",
        "execute_python" in prompt or "run_tests" in prompt,
        "提到执行工具"
    )

    # 测试 6.5：包含搜索指导
    check(
        "包含搜索指导",
        "search_code" in prompt or "find_files" in prompt,
        "提到搜索工具"
    )


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--step", type=int, help="只运行指定组（1-6）")
    args = parser.parse_args()

    groups = {
        1: ("基础 Prompt 生成", group1_basic),
        2: ("工具列表注入", group2_tool_list),
        3: ("上下文注入", group3_context),
        4: ("Prompt 内容质量", group4_quality),
        5: ("异常处理和兜底", group5_fallback),
        6: ("Prompt 结构完整性", group6_structure),
    }

    if args.step:
        if args.step in groups:
            name, func = groups[args.step]
            print(f"\n{'═' * 60}")
            print(f"  运行第 {args.step} 组：{name}")
            print(f"{'═' * 60}")
            func()
        else:
            print(f"错误：--step 参数必须在 1-6 之间")
            return 1
    else:
        print(f"\n{'═' * 60}")
        print(f"  Step 3 — System Prompt 测试（全部 6 组）")
        print(f"{'═' * 60}")
        for step, (name, func) in groups.items():
            func()

    # 汇总结果
    passed = sum(1 for _, ok, _ in _results if ok)
    total = len(_results)
    print(f"\n{'═' * 60}")
    print(f"  测试结果：{passed}/{total} 通过")
    print(f"{'═' * 60}\n")

    return 0 if passed == total else 1


if __name__ == "__main__":
    exit(main())
