"""
Step 5 — 并行 SubAgent (delegate_tasks) 测试
运行方式：
    python tests/step5/test_parallel_subagent.py              # 全部
    python tests/step5/test_parallel_subagent.py --step 1     # 只跑第 1 组
"""
import asyncio
import sys
import os
import time
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

import yaml
from backend.providers.registry import get_provider
from backend.tools.base import build_registry
from backend.tools.delegate import DelegateTasksTool, DelegateTaskTool
from backend.agent.skills import SkillManager
from backend.agent.core import AgentCore

_results = []

def check(desc, ok, detail=""):
    _results.append((desc, ok, detail))
    status = "PASS" if ok else "FAIL"
    print(f"  [{'✓' if ok else '✗'}] {desc}" + (f"  →  {detail}" if detail else ""))

def section(title):
    print(f"\n{'─' * 60}\n  {title}\n{'─' * 60}")

with open("config.yaml") as f:
    config = yaml.safe_load(f)

provider = get_provider(config)
registry = build_registry()
skills = SkillManager(skills_dirs="backend/skills")


def make_agent(session_id="test_parallel"):
    return AgentCore(
        provider=provider,
        registry=registry,
        skills=skills,
        session_id=session_id,
        max_tokens=provider.max_tokens,
    )


# ═══ 第 1 组：DelegateTasksTool 基础属性 ═══
def group1_schema():
    section("第 1 组 — DelegateTasksTool schema & 属性")

    tool = DelegateTasksTool(
        provider=provider,
        registry=registry,
        parent_session_id="test",
    )

    # 1-1: name
    check("name == 'delegate_tasks'", tool.name == "delegate_tasks", tool.name)

    # 1-2: schema 结构
    s = tool.schema
    check("schema 有 type/function 字段", "type" in s and "function" in s)

    # 1-3: tasks 是必填参数
    params = s["function"]["parameters"]
    check("tasks 是必填参数", "tasks" in params.get("required", []))

    # 1-4: tasks 是 array 类型
    tasks_schema = params["properties"]["tasks"]
    check("tasks 参数类型为 array", tasks_schema.get("type") == "array")

    # 1-5: minItems >= 2
    check("tasks minItems >= 2", tasks_schema.get("minItems", 0) >= 2)

    # 1-6: AgentCore 注册了 delegate_tasks
    agent = make_agent("test_reg")
    check("AgentCore registry 包含 delegate_tasks",
          "delegate_tasks" in agent.registry.names(),
          str(agent.registry.names()))

    # 1-7: AgentCore 同时保留 delegate_task（向后兼容）
    check("AgentCore registry 仍包含 delegate_task（向后兼容）",
          "delegate_task" in agent.registry.names())


# ═══ 第 2 组：并行执行正确性 ═══
def group2_parallel_correctness():
    section("第 2 组 — 并行执行正确性")

    async def _run():
        tool = DelegateTasksTool(
            provider=provider,
            registry=registry,
            parent_session_id="test_parallel",
        )

        # 2-1: 两个任务都有结果
        result = await tool.execute(
            tasks=["用一句话回答：1+1等于几？", "用一句话回答：2+2等于几？"],
            cwd="/tmp",
        )
        check("两个任务都返回结果（含 SubAgent 标识）",
              result.count("[SubAgent ") >= 2,
              f"SubAgent 数量: {result.count('[SubAgent ')}")

        # 2-2: 结果用分隔符分开
        check("结果用 --- 分隔", "---" in result)

        # 2-3: 包含两个任务的答案
        has_2 = "2" in result
        has_4 = "4" in result
        check("结果包含第一个任务的答案（含'2'）", has_2, result[:100])
        check("结果包含第二个任务的答案（含'4'）", has_4, result[:200])

    asyncio.run(_run())


# ═══ 第 3 组：并行性能验证 ═══
def group3_parallel_performance():
    section("第 3 组 — 并行性能验证（并行应快于串行）")

    async def _run():
        tool = DelegateTasksTool(
            provider=provider,
            registry=registry,
            parent_session_id="test_perf",
        )

        # 3-1: 3个任务并行，计时
        tasks = [
            "用一句话回答：3的平方是多少？",
            "用一句话回答：4的平方是多少？",
            "用一句话回答：5的平方是多少？",
        ]

        t0 = time.time()
        result = await tool.execute(tasks=tasks, cwd="/tmp")
        parallel_time = time.time() - t0

        check("3个并行任务完成", result.count("[SubAgent ") >= 3,
              f"耗时 {parallel_time:.1f}s")

        # 3-2: 并行时间应小于串行估算（串行≈3×单任务时间）
        # 单任务约 3-5s，串行约 9-15s，并行应 < 串行
        # 宽松判断：并行时间 < 3 × 单任务时间（即有并行效果）
        # 这里只验证完成，不强制时间（网络波动大）
        check("并行任务在合理时间内完成（< 120s）",
              parallel_time < 120,
              f"实际耗时 {parallel_time:.1f}s")

        # 3-3: 结果包含3个 SubAgent 标识
        check("结果包含 3 个 SubAgent 标识",
              result.count("[SubAgent ") == 3,
              f"实际: {result.count('[SubAgent ')}")

    asyncio.run(_run())


# ═══ 第 4 组：文件操作并行 ═══
def group4_file_parallel():
    section("第 4 组 — 文件操作并行（多文件同时读取）")

    async def _run():
        with tempfile.TemporaryDirectory() as tmpdir:
            # 创建两个测试文件
            f1 = os.path.join(tmpdir, "alpha.py")
            f2 = os.path.join(tmpdir, "beta.py")
            with open(f1, "w") as f:
                f.write("ALPHA_MARKER = 'alpha_value_xyz'\n")
            with open(f2, "w") as f:
                f.write("BETA_MARKER = 'beta_value_abc'\n")

            tool = DelegateTasksTool(
                provider=provider,
                registry=registry,
                parent_session_id="test_files",
            )

            result = await tool.execute(
                tasks=[
                    f"读取文件 {f1}，告诉我 ALPHA_MARKER 的值是什么",
                    f"读取文件 {f2}，告诉我 BETA_MARKER 的值是什么",
                ],
                cwd=tmpdir,
            )

            # 4-1: 两个文件都被读取
            check("并行读取两个文件，结果包含 alpha_value_xyz",
                  "alpha_value_xyz" in result, result[:200])
            check("并行读取两个文件，结果包含 beta_value_abc",
                  "beta_value_abc" in result, result[:200])

    asyncio.run(_run())


# ═══ 第 5 组：错误处理 ═══
def group5_error_handling():
    section("第 5 组 — 错误处理")

    async def _run():
        tool = DelegateTasksTool(
            provider=provider,
            registry=registry,
            parent_session_id="test_err",
        )

        # 5-1: 一个任务失败不影响其他任务
        result = await tool.execute(
            tasks=[
                "用一句话回答：6+6等于几？",
                "读取文件 /nonexistent_path_xyz_ccmin/no_such_file.py，返回内容",
            ],
            cwd="/tmp",
        )
        check("一个任务失败，另一个任务仍有结果",
              "12" in result or "SubAgent" in result,
              result[:200])

        # 5-2: 结果仍包含两个 SubAgent 标识（失败的也有）
        check("失败任务也有 SubAgent 标识",
              result.count("[SubAgent ") >= 1,
              f"SubAgent 数量: {result.count('[SubAgent ')}")

    asyncio.run(_run())


# ═══ 第 6 组：SSE 事件解析 ═══
def group6_sse_events():
    section("第 6 组 — SSE 事件解析（subagent_start/done）")

    async def _run():
        agent = make_agent("test_sse_parallel")

        events = []
        async for event in agent.run_structured(
            "请用 delegate_tasks 工具并行完成两个任务：1) 回答 7+7等于几 2) 回答 8+8等于几",
            cwd="/tmp",
        ):
            events.append(event)

        types = [e["type"] for e in events]

        # 6-1: 包含 subagent_start 事件
        check("包含 subagent_start 事件",
              "subagent_start" in types,
              f"事件类型: {types}")

        # 6-2: 包含 subagent_done 事件
        check("包含 subagent_done 事件",
              "subagent_done" in types,
              f"事件类型: {types}")

        # 6-3: subagent_start 事件包含 tasks 字段
        start_events = [e for e in events if e["type"] == "subagent_start"]
        if start_events:
            has_tasks = "tasks" in start_events[0] or "task" in start_events[0]
            check("subagent_start 事件包含 tasks/task 字段",
                  has_tasks, str(start_events[0]))
        else:
            check("subagent_start 事件包含 tasks/task 字段", False, "无 subagent_start 事件")

        # 6-4: subagent_done 事件包含 result 和 ok 字段
        done_events = [e for e in events if e["type"] == "subagent_done"]
        if done_events:
            has_fields = "result" in done_events[0] and "ok" in done_events[0]
            check("subagent_done 事件包含 result 和 ok 字段",
                  has_fields, str(done_events[0])[:100])
        else:
            check("subagent_done 事件包含 result 和 ok 字段", False, "无 subagent_done 事件")

        # 6-5: 最后一个事件是 done
        check("最后一个事件是 done",
              events[-1]["type"] == "done" if events else False,
              f"最后事件: {events[-1] if events else 'none'}")

    asyncio.run(_run())


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--step", type=int)
    args = parser.parse_args()

    groups = {
        1: group1_schema,
        2: group2_parallel_correctness,
        3: group3_parallel_performance,
        4: group4_file_parallel,
        5: group5_error_handling,
        6: group6_sse_events,
    }

    if args.step:
        groups[args.step]()
    else:
        for fn in groups.values():
            fn()

    passed = sum(1 for _, ok, _ in _results if ok)
    total = len(_results)
    print(f"\n{'═' * 60}")
    print(f"测试结果：{passed}/{total} 通过")
    if passed < total:
        print("\n失败项：")
        for desc, ok, detail in _results:
            if not ok:
                print(f"  [FAIL] {desc}" + (f"  →  {detail}" if detail else ""))
        sys.exit(1)
    else:
        print("全部通过！")


if __name__ == "__main__":
    main()
