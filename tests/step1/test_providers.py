"""
Step 1 — LLM Provider 层测试
==============================
运行方式（从项目根目录执行）：
    python tests/step1/test_providers.py              # 运行全部
    python tests/step1/test_providers.py --step 1     # 只跑第 1 组
    python tests/step1/test_providers.py --step 2     # 只跑第 2 组（需要真实 API）

分组：
  1 — 注册表 & 基本属性（无需 API 调用）
  2 — DeepSeek 真实 API（complete / stream / tool_calls）
  3 — Qwen 真实 API（可选）
  4 — enable_thinking 透传测试
  5 — R1 降级路径测试
"""
import asyncio
import sys
import os

# 项目根目录加入 path
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
os.chdir(ROOT)  # config.yaml 在项目根目录

import yaml
from backend.providers.registry import get_provider
from backend.providers.deepseek import DeepSeekProvider
from backend.providers.qwen import QwenProvider
from backend.providers.spark import SparkProvider
from backend.providers.glm import GLMProvider

# ─────────────────────────────────────────────────────────────
# 测试记录工具
# ─────────────────────────────────────────────────────────────
_results: list[tuple[str, bool, str]] = []

def check(desc: str, ok: bool, detail: str = "") -> None:
    _results.append((desc, ok, detail))
    mark = "PASS" if ok else "FAIL"
    line = f"  [{mark}] {desc}"
    if detail:
        line += f"  →  {detail}"
    print(line)

def section(title: str) -> None:
    print(f"\n{'─' * 50}")
    print(f"  {title}")
    print(f"{'─' * 50}")

# ─────────────────────────────────────────────────────────────
# 配置加载
# ─────────────────────────────────────────────────────────────
with open("config.yaml") as f:
    config = yaml.safe_load(f)


# ═════════════════════════════════════════════════════════════
# 第 1 组：注册表 & 基本属性（无需 API 调用）
# ═════════════════════════════════════════════════════════════
def group1_registry_and_attrs():
    section("第 1 组 — 注册表 & 基本属性")

    # 1-1: deepseek_v32 → DeepSeekProvider
    p = get_provider(config)
    check("get_provider(deepseek_v32) 返回 DeepSeekProvider", isinstance(p, DeepSeekProvider))

    # 1-2: qwen → QwenProvider
    cfg = {**config, "llm": {**config["llm"], "active_model": "qwen"}}
    p2 = get_provider(cfg)
    check("get_provider(qwen) 返回 QwenProvider", isinstance(p2, QwenProvider))

    # 1-3: spark_x1 → SparkProvider
    cfg = {**config, "llm": {**config["llm"], "active_model": "spark_x1"}}
    p3 = get_provider(cfg)
    check("get_provider(spark_x1) 返回 SparkProvider", isinstance(p3, SparkProvider))

    # 1-3b: glm4 → GLMProvider
    cfg = {**config, "llm": {**config["llm"], "active_model": "glm4"}}
    p4 = get_provider(cfg)
    check("get_provider(glm4) 返回 GLMProvider", isinstance(p4, GLMProvider))

    # 1-4: 不存在的 model 抛 ValueError
    try:
        cfg = {**config, "llm": {**config["llm"], "active_model": "nonexistent"}}
        get_provider(cfg)
        check("不存在的 active_model 抛 ValueError", False, "未抛出异常")
    except ValueError as e:
        check("不存在的 active_model 抛 ValueError", True, str(e)[:60])

    # 1-5: provider 属性正确
    p = get_provider(config)
    check("provider.model_id 已配置", bool(p.model_id), p.model_id)
    check("provider.max_tokens == 131072", p.max_tokens == 131072, str(p.max_tokens))
    check("provider.temperature == 0.1", p.temperature == 0.1, str(p.temperature))


# ═════════════════════════════════════════════════════════════
# 第 2 组：DeepSeek 真实 API
# ═════════════════════════════════════════════════════════════
def group2_deepseek_api():
    section("第 2 组 — DeepSeek V3.2 真实 API")

    async def _run():
        provider = get_provider(config)

        # 2-1: complete()
        try:
            reply = await provider.complete([{"role": "user", "content": "用一句话回答：1+1等于几？"}])
            check("complete() 返回非空字符串", isinstance(reply, str) and len(reply) > 0, repr(reply[:80]))
        except Exception as e:
            check("complete() 调用成功", False, str(e)[:100])

        # 2-2: stream()
        try:
            chunks = []
            async for token in provider.stream([{"role": "user", "content": "天空是什么颜色？用一句话回答。"}]):
                chunks.append(token)
            full = "".join(chunks)
            check("stream() 返回多个 chunk", len(chunks) > 1 and len(full) > 0,
                  f"{len(chunks)} chunks，reply={repr(full[:60])}")
        except Exception as e:
            check("stream() 调用成功", False, str(e)[:100])

        # 2-3: complete_with_tools() 触发 tool call
        dummy_tool = [{
            "type": "function",
            "function": {
                "name": "get_weather",
                "description": "获取城市天气",
                "parameters": {
                    "type": "object",
                    "properties": {"city": {"type": "string", "description": "城市名"}},
                    "required": ["city"],
                },
            },
        }]
        try:
            result = await provider.complete_with_tools(
                messages=[{"role": "user", "content": "北京今天天气怎么样？"}],
                tools=dummy_tool,
            )
            ok_struct = isinstance(result, dict) and "content" in result and "tool_calls" in result
            has_call = len(result.get("tool_calls", [])) > 0
            check("complete_with_tools() 返回 {content, tool_calls}", ok_struct)
            check("complete_with_tools() 触发了 tool call", has_call,
                  str(result.get("tool_calls", []))[:80])
        except Exception as e:
            check("complete_with_tools() 调用成功", False, str(e)[:100])

    asyncio.run(_run())


# ═════════════════════════════════════════════════════════════
# 第 3 组：Qwen 真实 API（可选）
# ═════════════════════════════════════════════════════════════
def group3_qwen_api():
    section("第 3 组 — Qwen 80B 真实 API（可选）")

    async def _run():
        cfg = {**config, "llm": {**config["llm"], "active_model": "qwen"}}
        provider = get_provider(cfg)
        try:
            reply = await provider.complete([{"role": "user", "content": "用一句话回答：2+2等于几？"}])
            check("Qwen complete() 返回非空字符串", isinstance(reply, str) and len(reply) > 0, repr(reply[:80]))
        except Exception as e:
            check("Qwen complete() 调用成功", False, str(e)[:100])

    asyncio.run(_run())


# ═════════════════════════════════════════════════════════════
# 第 4 组：enable_thinking 透传测试
# ═════════════════════════════════════════════════════════════
def group4_enable_thinking():
    section("第 4 组 — enable_thinking 透传测试")

    async def _run():
        provider = get_provider(config)
        try:
            reply = await provider.complete(
                [{"role": "user", "content": "1+1等于几？"}],
                extra_body={"enable_thinking": True},
            )
            check(
                "enable_thinking 参数透传不报错",
                isinstance(reply, str) and len(reply) > 0,
                repr(reply[:80]),
            )
        except Exception as e:
            check("enable_thinking 参数透传不报错", False, str(e)[:100])

    asyncio.run(_run())


# ═════════════════════════════════════════════════════════════
# 第 5 组：R1 降级路径测试
# ═════════════════════════════════════════════════════════════
def group5_r1_fallback():
    section("第 5 组 — R1 降级路径测试")

    async def _run():
        cfg = {**config, "llm": {**config["llm"], "active_model": "deepseek_r1"}}
        provider = get_provider(cfg)

        dummy_tool = [{
            "type": "function",
            "function": {
                "name": "read_file",
                "description": "读取文件内容",
                "parameters": {
                    "type": "object",
                    "properties": {"path": {"type": "string", "description": "文件路径"}},
                    "required": ["path"],
                },
            },
        }]

        try:
            result = await provider.complete_with_tools(
                messages=[{"role": "user", "content": "请使用 read_file 工具读取 /etc/hostname"}],
                tools=dummy_tool,
            )
            check("R1 complete_with_tools() 不报错（降级路径）", True)
            ok_struct = isinstance(result, dict) and "content" in result and "tool_calls" in result
            check("R1 返回标准格式 {content, tool_calls}", ok_struct, str(result)[:100])
        except Exception as e:
            check("R1 complete_with_tools() 不报错（降级路径）", False, str(e)[:100])
            check("R1 返回标准格式 {content, tool_calls}", False, "上一步已失败")

    asyncio.run(_run())


# ═════════════════════════════════════════════════════════════
# 第 6 组：GLM-4 真实 API（complete / stream / tool_calls / reasoning）
# ═════════════════════════════════════════════════════════════
def group6_glm_api():
    section("第 6 组 — GLM-4 真实 API")

    async def _run():
        cfg = {**config, "llm": {**config["llm"], "active_model": "glm4"}}
        provider = get_provider(cfg)
        check("get_provider(glm4) 返回 GLMProvider", isinstance(provider, GLMProvider))

        # 6-1: complete()
        try:
            reply = await provider.complete([{"role": "user", "content": "用一句话回答：1+1等于几？"}])
            check("GLM complete() 返回非空字符串", isinstance(reply, str) and len(reply) > 0, repr(reply[:80]))
        except Exception as e:
            check("GLM complete() 调用成功", False, str(e)[:100])

        # 6-2: stream()
        try:
            chunks = []
            async for token in provider.stream([{"role": "user", "content": "天空是什么颜色？用一句话回答。"}]):
                chunks.append(token)
            full = "".join(chunks)
            check("GLM stream() 返回 chunk 且非空", len(chunks) >= 1 and len(full) > 0,
                  f"{len(chunks)} chunks，reply={repr(full[:60])}")
        except Exception as e:
            check("GLM stream() 调用成功", False, str(e)[:100])

        # 6-3: complete_with_tools() 触发 tool call
        dummy_tool = [{
            "type": "function",
            "function": {
                "name": "get_weather",
                "description": "获取城市天气",
                "parameters": {
                    "type": "object",
                    "properties": {"city": {"type": "string", "description": "城市名"}},
                    "required": ["city"],
                },
            },
        }]
        try:
            result = await provider.complete_with_tools(
                messages=[{"role": "user", "content": "北京今天天气怎么样？"}],
                tools=dummy_tool,
            )
            ok_struct = isinstance(result, dict) and "content" in result and "tool_calls" in result
            has_call = len(result.get("tool_calls", [])) > 0
            check("GLM complete_with_tools() 返回 {content, tool_calls}", ok_struct)
            check("GLM complete_with_tools() 触发了 tool call", has_call,
                  str(result.get("tool_calls", []))[:80])
        except Exception as e:
            check("GLM complete_with_tools() 调用成功", False, str(e)[:100])

        # 6-4: complete_with_reasoning() 返回 reasoning_content
        try:
            reasoning, content = await provider.complete_with_reasoning(
                [{"role": "user", "content": "9.9和9.11谁更大？请推理后回答。"}]
            )
            check("GLM complete_with_reasoning() 返回 reasoning_content",
                  isinstance(reasoning, str) and len(reasoning) > 0,
                  f"reasoning={repr(reasoning[:80])}")
            check("GLM complete_with_reasoning() 返回 content",
                  isinstance(content, str) and len(content) > 0,
                  f"content={repr(content[:80])}")
        except Exception as e:
            check("GLM complete_with_reasoning() 调用成功", False, str(e)[:100])

    asyncio.run(_run())


# ─────────────────────────────────────────────────────────────
# 入口
# ─────────────────────────────────────────────────────────────
def main():
    args = sys.argv[1:]
    step = None
    if "--step" in args:
        idx = args.index("--step")
        if idx + 1 < len(args):
            step = int(args[idx + 1])

    if step is None or step == 1:
        group1_registry_and_attrs()
    if step is None or step == 2:
        group2_deepseek_api()
    if step is None or step == 3:
        group3_qwen_api()
    if step is None or step == 4:
        group4_enable_thinking()
    if step is None or step == 5:
        group5_r1_fallback()
    if step is None or step == 6:
        group6_glm_api()

    # 汇总
    print(f"\n{'=' * 50}")
    passed = sum(1 for _, ok, _ in _results if ok)
    total = len(_results)
    print(f"测试结果：{passed}/{total} 通过")
    if passed < total:
        print("\n失败项：")
        for desc, ok, detail in _results:
            if not ok:
                print(f"  [FAIL] {desc}  →  {detail}")
        sys.exit(1)
    else:
        print("全部通过！")


if __name__ == "__main__":
    main()
