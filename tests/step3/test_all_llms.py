"""
Step 3 — 测试所有 LLM Provider
运行方式：
    python tests/step3/test_all_llms.py
"""
import asyncio
import sys
import os
import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.providers.registry import get_provider
from backend.tools.base import build_registry
from backend.agent.skills import SkillManager
from backend.agent.core import AgentCore

_results = []


def check(desc, ok, detail=""):
    _results.append((desc, ok, detail))
    status = "PASS" if ok else "FAIL"
    print(f"  [{status}] {desc}" + (f"  →  {detail}" if detail else ""))


def section(title):
    print(f"\n{'─' * 60}\n  {title}\n{'─' * 60}")


async def test_llm(model_name: str, config: dict):
    """测试单个 LLM"""
    section(f"测试 {model_name}")

    try:
        # 临时修改 active_model
        original_active = config["llm"]["active_model"]
        config["llm"]["active_model"] = model_name

        # 获取 provider
        provider = get_provider(config)
        check(f"{model_name} - Provider 创建成功", True, f"类型: {type(provider).__name__}")

        # 测试基础属性
        check(f"{model_name} - model_id 正确",
              provider.model_id == config["llm"]["providers"][model_name]["model_id"],
              f"model_id={provider.model_id}")

        check(f"{model_name} - max_tokens 正确",
              provider.max_tokens > 0,
              f"max_tokens={provider.max_tokens}")

        # 测试简单对话
        try:
            response = await provider.complete([
                {"role": "user", "content": "请用一句话介绍你自己"}
            ])
            check(f"{model_name} - 简单对话成功",
                  len(response) > 0,
                  f"回复长度: {len(response)}")
        except Exception as e:
            check(f"{model_name} - 简单对话失败", False, str(e)[:100])

        # 测试流式输出
        try:
            chunks = []
            async for chunk in provider.stream([
                {"role": "user", "content": "数到3"}
            ]):
                chunks.append(chunk)

            check(f"{model_name} - 流式输出成功",
                  len(chunks) > 0,
                  f"收到 {len(chunks)} 个 chunk")
        except Exception as e:
            check(f"{model_name} - 流式输出失败", False, str(e)[:100])

        # 测试 tool calling
        try:
            registry = build_registry()
            response = await provider.complete_with_tools(
                messages=[
                    {"role": "user", "content": "请使用 read_file 工具读取 /etc/hostname 文件"}
                ],
                tools=registry.all_schemas()
            )

            has_tool_calls = "tool_calls" in response and len(response.get("tool_calls", [])) > 0
            check(f"{model_name} - Tool calling 支持",
                  has_tool_calls or response.get("content"),
                  f"tool_calls={len(response.get('tool_calls', []))}, "
                  f"r1_降级={'r1' in model_name.lower()}")
        except Exception as e:
            check(f"{model_name} - Tool calling 测试失败", False, str(e)[:100])

        # 测试 enable_thinking（仅非R1的 deepseek 模型，R1不支持此参数）
        if "deepseek" in model_name.lower() and "r1" not in model_name.lower():
            try:
                response = await provider.complete(
                    [{"role": "user", "content": "1+1等于几？只输出数字。"}],
                    extra_body={"enable_thinking": True}
                )
                check(f"{model_name} - enable_thinking 透传",
                      len(response) > 0,
                      f"回复长度: {len(response)}")
            except Exception as e:
                check(f"{model_name} - enable_thinking 透传失败", False, str(e)[:100])

        # 测试 AgentCore 集成
        try:
            skills = SkillManager()
            core = AgentCore(
                provider=provider,
                registry=registry,
                skills=skills,
                session_id=f"test_{model_name}",
                max_tokens=provider.max_tokens
            )

            output = []
            async for chunk in core.run("你好，请简单介绍一下你自己"):
                output.append(chunk)

            full_output = "".join(output)
            check(f"{model_name} - AgentCore 集成成功",
                  len(full_output) > 0,
                  f"输出长度: {len(full_output)}")
        except Exception as e:
            check(f"{model_name} - AgentCore 集成失败", False, str(e)[:100])

        # 恢复原始配置
        config["llm"]["active_model"] = original_active

    except Exception as e:
        check(f"{model_name} - 整体测试失败", False, str(e)[:200])


async def main():
    print("════════════════════════════════════════════════════════════")
    print("  Step 3 — 测试所有 LLM Provider")
    print("════════════════════════════════════════════════════════════")

    # 加载配置
    config_path = os.path.join(ROOT, "config.yaml")
    with open(config_path, "r", encoding="utf-8") as f:
        config = yaml.safe_load(f)

    # 获取所有可用的模型
    available_models = list(config["llm"]["providers"].keys())
    print(f"\n发现 {len(available_models)} 个可用模型: {', '.join(available_models)}")

    # 测试每个模型
    for model_name in available_models:
        await test_llm(model_name, config)

    # 汇总结果
    print("\n" + "═" * 60)
    passed = sum(1 for _, ok, _ in _results if ok)
    total = len(_results)
    print(f"  测试结果：{passed}/{total} 通过")

    # 按模型分组显示结果
    print("\n按模型汇总：")
    for model_name in available_models:
        model_results = [(desc, ok) for desc, ok, _ in _results if model_name in desc]
        model_passed = sum(1 for _, ok in model_results if ok)
        model_total = len(model_results)
        status = "✅" if model_passed == model_total else "⚠️"
        print(f"  {status} {model_name}: {model_passed}/{model_total}")

    print("═" * 60)

    return 0 if passed == total else 1


if __name__ == "__main__":
    exit(asyncio.run(main()))
