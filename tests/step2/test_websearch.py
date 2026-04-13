"""
Step 2 — 联网搜索工具测试（web_search）
========================================
运行方式（从项目根目录执行）：
    python tests/step2/test_websearch.py              # 运行全部
    python tests/step2/test_websearch.py --step 1     # 只跑 schema & 属性（无需网络）
    python tests/step2/test_websearch.py --step 2     # 只跑真实搜索（需要网络）

注意：网络不可用时，真实搜索测试会自动跳过（SKIP），不计为失败。
"""
import asyncio
import sys
import os

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.tools.web_search import WebSearchTool

# ─────────────────────────────────────────────────────────────
_results: list[tuple[str, bool, str]] = []

def check(desc: str, ok: bool, detail: str = "") -> None:
    _results.append((desc, ok, detail))
    mark = "PASS" if ok else "FAIL"
    line = f"  [{mark}] {desc}"
    if detail:
        line += f"  →  {detail}"
    print(line)

def skip(desc: str, reason: str) -> None:
    print(f"  [SKIP] {desc}  →  {reason}")

def section(title: str) -> None:
    print(f"\n{'─' * 55}")
    print(f"  {title}")
    print(f"{'─' * 55}")

def is_network_error(result: str) -> bool:
    keywords = ["搜索失败", "ConnectionError", "Timeout", "timeout",
                "ConnectTimeout", "Failed to establish", "Connection refused"]
    return any(k in result for k in keywords)


# ═════════════════════════════════════════════════════════════
# 第 1 组：schema & 属性（无需网络）
# ═════════════════════════════════════════════════════════════
def group1_schema():
    section("第 1 组 — schema & 属性（无需网络）")
    tool = WebSearchTool()

    # 1-1: name
    check("name == 'web_search'", tool.name == "web_search", tool.name)

    # 1-2: schema 结构
    s = tool.schema
    check("schema 有 type 字段", "type" in s, str(list(s.keys())))
    check("schema 有 function 字段", "function" in s, str(list(s.keys())))
    check("schema.function.name == 'web_search'", s["function"]["name"] == "web_search")
    check("schema.function 有 description", len(s["function"].get("description", "")) > 0)

    # 1-3: 参数定义
    params = s["function"]["parameters"]
    check("query 是必填参数", "query" in params.get("required", []))
    check("有 max_results 可选参数", "max_results" in params["properties"])


# ═════════════════════════════════════════════════════════════
# 第 2 组：真实搜索（需要网络）
# ═════════════════════════════════════════════════════════════
async def group2_real_search():
    section("第 2 组 — 真实搜索（需要网络）")
    tool = WebSearchTool()

    # 2-1: 英文搜索，结果格式验证
    result = await tool.execute(query="python asyncio tutorial")
    if is_network_error(result):
        skip("英文搜索 → 结果包含 URL 和摘要", "网络不可用")
    else:
        check("英文搜索 → 返回非空字符串", isinstance(result, str) and len(result) > 0)
        check("英文搜索 → 结果包含 URL:", "URL:" in result, repr(result[:80]))
        check("英文搜索 → 结果包含摘要:", "摘要:" in result, repr(result[:80]))
        check("英文搜索 → 结果有编号 [1]", "[1]" in result, repr(result[:80]))

    # 2-2: 中文搜索
    result = await tool.execute(query="Python 协程 教程")
    if is_network_error(result):
        skip("中文搜索 → 返回结果", "网络不可用")
    else:
        check("中文搜索 → 返回非空字符串", isinstance(result, str) and len(result) > 0)
        check("中文搜索 → 包含 URL:", "URL:" in result, repr(result[:80]))

    # 2-3: max_results=1，只返回 1 条
    result = await tool.execute(query="python asyncio", max_results=1)
    if is_network_error(result):
        skip("max_results=1 → 只返回 1 条", "网络不可用")
    else:
        check("max_results=1 → 有 [1]", "[1]" in result, repr(result[:80]))
        check("max_results=1 → 没有 [2]", "[2]" not in result, repr(result[:80]))

    # 2-4: max_results=3，不超过 3 条
    result = await tool.execute(query="python list comprehension", max_results=3)
    if is_network_error(result):
        skip("max_results=3 → 不超过 3 条", "网络不可用")
    else:
        check("max_results=3 → 没有 [4]", "[4]" not in result, repr(result[:80]))

    # 2-5: 技术搜索（FastAPI SSE）
    result = await tool.execute(query="fastapi SSE streaming example")
    if is_network_error(result):
        skip("技术搜索 FastAPI SSE → 返回结果", "网络不可用")
    else:
        check("技术搜索 → 返回非空字符串", isinstance(result, str) and len(result) > 0)

    # 2-6: 错误信息搜索
    result = await tool.execute(query="ModuleNotFoundError No module named aiohttp")
    if is_network_error(result):
        skip("错误信息搜索 → 返回结果", "网络不可用")
    else:
        check("错误信息搜索 → 包含 URL:", "URL:" in result, repr(result[:80]))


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
        group1_schema()
    if step is None or step == 2:
        asyncio.run(group2_real_search())

    print(f"\n{'=' * 55}")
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
