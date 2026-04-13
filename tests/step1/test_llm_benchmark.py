"""
Step 1 — LLM 性能基准测试
运行方式：
    python tests/step1/test_llm_benchmark.py              # 测试所有模型全部场景
    python tests/step1/test_llm_benchmark.py --model deepseek_v32   # 只测试指定模型
    python tests/step1/test_llm_benchmark.py --scene A    # 只测试指定场景
"""
import asyncio
import sys
import os
import time
import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from backend.providers.registry import get_provider_by_name
from backend.tools.base import build_registry

_results = []


def check(desc, ok, detail=""):
    _results.append((desc, ok, detail))
    status = "PASS" if ok else "FAIL"
    print(f"  [{status}] {desc}" + (f"  →  {detail}" if detail else ""))


def section(title):
    print(f"\n{'─' * 65}\n  {title}\n{'─' * 65}")


# ═══ 场景定义 ═══

BUGGY_CODE = '''
def find_max(lst):
    max_val = lst[0]
    for i in range(len(lst)):
        if lst[i] > max_val
            max_val = lst[i]
    return max_val
'''.strip()

SCENES = {
    "A": {
        "name": "简单问答",
        "prompt": "1+1等于几？只输出数字，不要任何其他内容。",
        "check": lambda r: "2" in r,
        "check_desc": "回复包含 '2'",
    },
    "B": {
        "name": "代码生成",
        "prompt": "写一个Python函数，输入一个列表，返回去重后的列表并保持原始顺序。只输出代码，不要解释。",
        "check": lambda r: "def " in r and len(r) > 20,
        "check_desc": "回复包含 'def' 且长度>20",
    },
    "C": {
        "name": "代码修复",
        "prompt": f"以下Python代码有语法错误，请找出并简单说明：\n```python\n{BUGGY_CODE}\n```\n只描述错误，不超过两句话。",
        "check": lambda r: any(kw in r for kw in ["语法", "缺少", "冒号", "SyntaxError", ":", "syntax", "missing", "错误"]),
        "check_desc": "回复描述了语法错误",
    },
    "D": {
        "name": "工具调用",
        "prompt": "请使用 read_file 工具读取 /etc/hostname 文件",
        "check": None,  # Checked separately for tool_calls
        "check_desc": "触发了 tool_call",
    },
}


async def run_scene(provider, model_name: str, scene_key: str, tools=None, runs: int = 3) -> dict:
    """Run a single scene multiple times and return stats."""
    scene = SCENES[scene_key]
    timings = []
    passes = 0

    for run_idx in range(runs):
        start = time.time()
        try:
            if scene_key == "D":
                # Tool calling scene
                response = await provider.complete_with_tools(
                    messages=[{"role": "user", "content": scene["prompt"]}],
                    tools=tools or []
                )
                elapsed = time.time() - start
                has_tool_calls = len(response.get("tool_calls", [])) > 0
                ok = has_tool_calls or bool(response.get("content"))
                passes += 1 if has_tool_calls else 0
            else:
                reply = await provider.complete([{"role": "user", "content": scene["prompt"]}])
                elapsed = time.time() - start
                ok = scene["check"](reply) if scene["check"] else True
                passes += 1 if ok else 0

            timings.append(elapsed)
        except Exception as e:
            elapsed = time.time() - start
            timings.append(elapsed)
            # Don't count as pass

    avg_time = sum(timings) / len(timings) if timings else 0
    stability = passes / runs * 100

    return {
        "passes": passes,
        "runs": runs,
        "avg_time": avg_time,
        "stability": stability,
    }


async def test_model(model_name: str, config: dict, scenes: list[str], runs: int = 3):
    section(f"测试模型: {model_name}")

    try:
        provider = get_provider_by_name(config, model_name)
        check(f"{model_name} - Provider 创建", True, type(provider).__name__)
    except Exception as e:
        check(f"{model_name} - Provider 创建失败", False, str(e)[:100])
        return {}

    registry = build_registry()
    tools = registry.all_schemas()

    model_stats = {}
    for scene_key in scenes:
        scene = SCENES[scene_key]
        print(f"\n  场景 {scene_key}: {scene['name']} (运行 {runs} 次)...")

        try:
            stats = await run_scene(provider, model_name, scene_key, tools=tools, runs=runs)
            model_stats[scene_key] = stats

            check(
                f"{model_name} - 场景{scene_key} ({scene['name']})",
                stats["passes"] > 0,
                f"通过 {stats['passes']}/{runs} 次, 平均 {stats['avg_time']:.1f}s, 稳定性 {stats['stability']:.0f}%"
            )
        except Exception as e:
            check(f"{model_name} - 场景{scene_key} 异常", False, str(e)[:100])
            model_stats[scene_key] = {"passes": 0, "runs": runs, "avg_time": 0, "stability": 0}

    return model_stats


async def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", type=str, help="只测试指定模型")
    parser.add_argument("--scene", type=str, help="只测试指定场景 (A/B/C/D)")
    parser.add_argument("--runs", type=int, default=3, help="每个场景运行次数")
    args = parser.parse_args()

    print("════════════════════════════════════════════════════════════════")
    print("  Step 1 — LLM 性能基准测试")
    print("════════════════════════════════════════════════════════════════")

    config_path = os.path.join(ROOT, "config.yaml")
    with open(config_path, "r", encoding="utf-8") as f:
        config = yaml.safe_load(f)

    all_models = list(config["llm"]["providers"].keys())
    models = [args.model] if args.model else all_models
    scenes = [args.scene.upper()] if args.scene else list(SCENES.keys())
    runs = args.runs

    scene_labels = [f"{k}({SCENES[k]['name']})" for k in scenes]
    print(f"\n测试模型: {models}")
    print(f"测试场景: {scene_labels}")
    print(f"每场景运行次数: {runs}")

    all_stats: dict[str, dict] = {}
    for model_name in models:
        if model_name not in config["llm"]["providers"]:
            print(f"\n  [跳过] 模型 '{model_name}' 未在 config.yaml 中定义")
            continue
        stats = await test_model(model_name, config, scenes, runs=runs)
        all_stats[model_name] = stats

    # ─── 汇总表格 ───
    print("\n\n" + "═" * 65)
    print("  性能基准测试汇总")
    print("═" * 65)

    # Header
    scene_headers = " | ".join(f"场景{k}({SCENES[k]['name'][:3]})" for k in scenes)
    print(f"  {'模型':<15} | {scene_headers} | 平均延迟 | 稳定性")
    print("  " + "-" * 63)

    for model_name in models:
        if model_name not in all_stats:
            continue
        stats = all_stats[model_name]
        scene_cells = []
        all_times = []
        all_stabilities = []
        for k in scenes:
            s = stats.get(k, {})
            if s.get("passes", 0) > 0:
                cell = f"{'PASS':<6}"
            else:
                cell = f"{'FAIL':<6}"
            scene_cells.append(cell)
            if s.get("avg_time", 0) > 0:
                all_times.append(s["avg_time"])
            all_stabilities.append(s.get("stability", 0))

        avg_time = sum(all_times) / len(all_times) if all_times else 0
        avg_stability = sum(all_stabilities) / len(all_stabilities) if all_stabilities else 0
        scene_str = " | ".join(scene_cells)
        print(f"  {model_name:<15} | {scene_str} | {avg_time:>6.1f}s   | {avg_stability:>5.0f}%")

    print("═" * 65)

    # Summary
    passed = sum(1 for _, ok, _ in _results if ok)
    total = len(_results)
    print(f"\n  测试结果：{passed}/{total} 通过")
    if passed < total:
        print("\n  失败项：")
        for desc, ok, detail in _results:
            if not ok:
                print(f"    [FAIL] {desc}  →  {detail}")
    print("═" * 65)

    return 0 if passed == total else 1


if __name__ == "__main__":
    exit(asyncio.run(main()))
