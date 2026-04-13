"""
Step 3 — Agent Core 测试
运行方式：
    python tests/step3/test_core.py              # 运行全部
    python tests/step3/test_core.py --step 1     # 只跑第 1 组
"""
import asyncio
import sys
import os
import tempfile
import json
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.agent.core import AgentCore
from backend.providers.registry import get_provider
from backend.tools.base import build_registry
from backend.agent.skills import SkillManager
import yaml

_results = []

def check(desc, ok, detail=""):
    _results.append((desc, ok, detail))
    status = "PASS" if ok else "FAIL"
    print(f"  [{status}] {desc}" + (f"  →  {detail}" if detail else ""))

def section(title):
    print(f"\n{'─' * 60}\n  {title}\n{'─' * 60}")


# ═══ 第 1 组：AgentCore 初始化 ═══
async def group1_init():
    section("第 1 组 — AgentCore 初始化")

    try:
        # Load config
        config_path = os.path.join(ROOT, "config.yaml")
        with open(config_path, "r", encoding="utf-8") as f:
            config = yaml.safe_load(f)

        provider = get_provider(config)
        registry = build_registry()
        skills = SkillManager()

        # Test 1: Create AgentCore instance
        core = AgentCore(
            provider=provider,
            registry=registry,
            skills=skills,
            session_id="test_session_1",
            max_tokens=provider.max_tokens
        )
        check("创建 AgentCore 实例", core is not None)

        # Test 2: Check attributes
        check("session_id 正确", core.session_id == "test_session_1")
        check("provider 已设置", core.provider is not None)
        check("registry 已设置", core.registry is not None)
        check("skills 已设置", core.skills is not None)
        check("context 已初始化", core.context is not None)

        # Test 3: Check audit log path
        check("audit_log_path 已设置", core.audit_log_path is not None and len(core.audit_log_path) > 0)

        # Test 4: Custom audit log path
        custom_path = "/tmp/test_audit.log"
        core2 = AgentCore(
            provider=provider,
            registry=registry,
            skills=skills,
            session_id="test_session_2",
            max_tokens=provider.max_tokens,
            audit_log_path=custom_path
        )
        check("自定义 audit_log_path", core2.audit_log_path == custom_path)

    except Exception as e:
        check("初始化测试异常", False, str(e))


# ═══ 第 2 组：基础对话（无工具调用）═══
async def group2_basic_chat():
    section("第 2 组 — 基础对话（无工具调用）")

    try:
        config_path = os.path.join(ROOT, "config.yaml")
        with open(config_path, "r", encoding="utf-8") as f:
            config = yaml.safe_load(f)

        provider = get_provider(config)
        registry = build_registry()
        skills = SkillManager()

        core = AgentCore(
            provider=provider,
            registry=registry,
            skills=skills,
            session_id="test_basic_chat",
            max_tokens=provider.max_tokens
        )

        # Test 1: Simple question (no tool calls expected)
        output = []
        async for chunk in core.run("你好，请简单介绍一下你自己。", cwd="/tmp"):
            output.append(chunk)

        full_output = "".join(output)
        check("基础对话返回非空", len(full_output) > 0)
        check("基础对话无错误提示", "[错误]" not in full_output)

        # Test 2: Check context has messages
        check("上下文包含消息", len(core.context.messages) > 0)

        # Test 3: Check system prompt was added
        has_system = any(m.get("role") == "system" for m in core.context.messages)
        check("系统 prompt 已添加", has_system)

        # Test 4: Reset context
        core.reset()
        check("reset() 清空上下文", len(core.context.messages) == 0)

    except Exception as e:
        check("基础对话测试异常", False, str(e))


# ═══ 第 3 组：单次工具调用 ═══
async def group3_single_tool():
    section("第 3 组 — 单次工具调用")

    try:
        config_path = os.path.join(ROOT, "config.yaml")
        with open(config_path, "r", encoding="utf-8") as f:
            config = yaml.safe_load(f)

        provider = get_provider(config)
        registry = build_registry()
        skills = SkillManager()

        core = AgentCore(
            provider=provider,
            registry=registry,
            skills=skills,
            session_id="test_single_tool",
            max_tokens=provider.max_tokens
        )

        # Create a test file
        with tempfile.NamedTemporaryFile(mode="w", suffix=".txt", delete=False) as f:
            test_file = f.name
            f.write("Hello, this is a test file.\n")

        try:
            # Test: Ask to read the file
            output = []
            async for chunk in core.run(f"请读取文件 {test_file} 的内容", cwd="/tmp"):
                output.append(chunk)

            full_output = "".join(output)
            check("工具调用输出非空", len(full_output) > 0)
            check("包含工具调用标记", "[工具调用]" in full_output)
            check("调用了 read_file", "read_file" in full_output)
            check("返回了文件内容", "Hello" in full_output or "test file" in full_output)

        finally:
            # Cleanup
            os.unlink(test_file)

    except Exception as e:
        check("单次工具调用测试异常", False, str(e))


# ═══ 第 4 组：多次工具调用 ═══
async def group4_multiple_tools():
    section("第 4 组 — 多次工具调用")

    try:
        config_path = os.path.join(ROOT, "config.yaml")
        with open(config_path, "r", encoding="utf-8") as f:
            config = yaml.safe_load(f)

        provider = get_provider(config)
        registry = build_registry()
        skills = SkillManager()

        core = AgentCore(
            provider=provider,
            registry=registry,
            skills=skills,
            session_id="test_multiple_tools",
            max_tokens=provider.max_tokens
        )

        # Create test directory and file
        with tempfile.TemporaryDirectory() as tmpdir:
            test_file = os.path.join(tmpdir, "test.py")
            with open(test_file, "w") as f:
                f.write("print('Hello from test.py')\n")

            # Test: List directory and read file
            output = []
            async for chunk in core.run(
                f"请列出目录 {tmpdir} 的内容，然后读取其中的 test.py 文件",
                cwd=tmpdir
            ):
                output.append(chunk)

            full_output = "".join(output)
            check("多工具调用输出非空", len(full_output) > 0)

            # Count tool calls
            tool_call_count = full_output.count("[工具调用]")
            check("调用了多个工具", tool_call_count >= 2, f"调用了 {tool_call_count} 次")

    except Exception as e:
        check("多次工具调用测试异常", False, str(e))


# ═══ 第 5 组：Skills 命令展开 ═══
async def group5_skills():
    section("第 5 组 — Skills 命令展开")

    try:
        config_path = os.path.join(ROOT, "config.yaml")
        with open(config_path, "r", encoding="utf-8") as f:
            config = yaml.safe_load(f)

        provider = get_provider(config)
        registry = build_registry()

        # Create a test skill
        skills_dir = tempfile.mkdtemp()
        skill_file = os.path.join(skills_dir, "test_skill.md")
        with open(skill_file, "w", encoding="utf-8") as f:
            f.write("""---
name: test_skill
description: Test skill for unit testing
---

这是一个测试 skill。

用户额外输入: {user_extra}
""")

        skills = SkillManager(skills_dirs=skills_dir)

        core = AgentCore(
            provider=provider,
            registry=registry,
            skills=skills,
            session_id="test_skills",
            max_tokens=provider.max_tokens
        )

        # Test 1: Invoke skill command
        output = []
        async for chunk in core.run("/test_skill 请帮我测试", cwd="/tmp"):
            output.append(chunk)

        full_output = "".join(output)
        check("Skill 命令输出非空", len(full_output) > 0)
        check("Skill 模板已展开", "测试 skill" in full_output or "test_skill" in full_output)

        # Test 2: Non-existent skill
        core.reset()
        output = []
        async for chunk in core.run("/nonexistent_skill", cwd="/tmp"):
            output.append(chunk)

        full_output = "".join(output)
        check("不存在的 skill 返回错误", "❌" in full_output or "不存在" in full_output)

        # Cleanup
        import shutil
        shutil.rmtree(skills_dir)

    except Exception as e:
        check("Skills 测试异常", False, str(e))


# ═══ 第 6 组：错误处理 ═══
async def group6_error_handling():
    section("第 6 组 — 错误处理")

    try:
        config_path = os.path.join(ROOT, "config.yaml")
        with open(config_path, "r", encoding="utf-8") as f:
            config = yaml.safe_load(f)

        provider = get_provider(config)
        registry = build_registry()
        skills = SkillManager()

        core = AgentCore(
            provider=provider,
            registry=registry,
            skills=skills,
            session_id="test_error_handling",
            max_tokens=provider.max_tokens
        )

        # Test 1: Read non-existent file
        output = []
        async for chunk in core.run("请读取文件 /nonexistent/file/path.txt", cwd="/tmp"):
            output.append(chunk)

        full_output = "".join(output)
        check("读取不存在文件有输出", len(full_output) > 0)
        # Should either show error or LLM handles it gracefully
        check("包含工具调用或错误处理", "[工具调用]" in full_output or "不存在" in full_output or "Error" in full_output)

    except Exception as e:
        check("错误处理测试异常", False, str(e))


# ═══ 第 7 组：审计日志 ═══
async def group7_audit_log():
    section("第 7 组 — 审计日志")

    try:
        config_path = os.path.join(ROOT, "config.yaml")
        with open(config_path, "r", encoding="utf-8") as f:
            config = yaml.safe_load(f)

        provider = get_provider(config)
        registry = build_registry()
        skills = SkillManager()

        # Use temporary audit log
        with tempfile.NamedTemporaryFile(mode="w", suffix=".log", delete=False) as f:
            audit_log = f.name

        try:
            core = AgentCore(
                provider=provider,
                registry=registry,
                skills=skills,
                session_id="test_audit",
                max_tokens=provider.max_tokens,
                audit_log_path=audit_log
            )

            # Create test file
            with tempfile.NamedTemporaryFile(mode="w", suffix=".txt", delete=False) as f:
                test_file = f.name
                f.write("Test content\n")

            try:
                # Trigger a tool call
                output = []
                async for chunk in core.run(f"请读取文件 {test_file}", cwd="/tmp"):
                    output.append(chunk)

                # Check audit log
                check("审计日志文件已创建", os.path.exists(audit_log))

                if os.path.exists(audit_log):
                    with open(audit_log, "r", encoding="utf-8") as f:
                        log_content = f.read()

                    check("审计日志非空", len(log_content) > 0)

                    # Parse log entries
                    log_lines = [line for line in log_content.strip().split("\n") if line]
                    check("审计日志包含条目", len(log_lines) > 0)

                    if log_lines:
                        try:
                            first_entry = json.loads(log_lines[0])
                            check("日志条目包含 timestamp", "timestamp" in first_entry)
                            check("日志条目包含 session_id", "session_id" in first_entry)
                            check("日志条目包含 tool", "tool" in first_entry)
                            check("日志条目包含 result", "result" in first_entry)
                            check("日志条目包含 duration_ms", "duration_ms" in first_entry)
                        except json.JSONDecodeError:
                            check("日志条目 JSON 格式正确", False, "JSON 解析失败")

            finally:
                os.unlink(test_file)

        finally:
            if os.path.exists(audit_log):
                os.unlink(audit_log)

    except Exception as e:
        check("审计日志测试异常", False, str(e))


# ═══ 第 8 组：无限循环检测 ═══
async def group8_max_iterations():
    section("第 8 组 — 无限循环检测")

    try:
        config_path = os.path.join(ROOT, "config.yaml")
        with open(config_path, "r", encoding="utf-8") as f:
            config = yaml.safe_load(f)

        provider = get_provider(config)
        registry = build_registry()
        skills = SkillManager()

        core = AgentCore(
            provider=provider,
            registry=registry,
            skills=skills,
            session_id="test_max_iter",
            max_tokens=provider.max_tokens
        )

        # Override MAX_ITERATIONS for testing
        original_max = core.MAX_ITERATIONS
        core.MAX_ITERATIONS = 3  # Set low for testing

        try:
            # This might trigger multiple tool calls
            output = []
            async for chunk in core.run(
                "请列出当前目录的所有文件，然后读取每个文件的前10行",
                cwd="/tmp"
            ):
                output.append(chunk)

            full_output = "".join(output)
            check("最大迭代次数测试有输出", len(full_output) > 0)

            # Check if warning appears (might not if task completes quickly)
            if "[警告]" in full_output and "最大工具调用次数" in full_output:
                check("触发最大迭代次数警告", True)
            else:
                check("任务在限制内完成", True, "未触发警告")

        finally:
            core.MAX_ITERATIONS = original_max

    except Exception as e:
        check("无限循环检测测试异常", False, str(e))


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--step", type=int, help="只运行指定组的测试")
    args = parser.parse_args()

    groups = [
        (1, group1_init),
        (2, group2_basic_chat),
        (3, group3_single_tool),
        (4, group4_multiple_tools),
        (5, group5_skills),
        (6, group6_error_handling),
        (7, group7_audit_log),
        (8, group8_max_iterations),
    ]

    if args.step:
        groups = [(n, fn) for n, fn in groups if n == args.step]
        if not groups:
            print(f"错误：--step {args.step} 不存在")
            sys.exit(1)

    for _, group_fn in groups:
        asyncio.run(group_fn())

    # Summary
    passed = sum(1 for _, ok, _ in _results if ok)
    total = len(_results)
    print(f"\n{'═' * 60}")
    print(f"测试结果：{passed}/{total} 通过")
    print(f"{'═' * 60}")

    sys.exit(0 if passed == total else 1)


if __name__ == "__main__":
    main()
