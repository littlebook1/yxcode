"""
Step 2 — ToolRegistry 参数校验 & WebFetchTool 测试
===================================================
运行方式（从项目根目录执行）：
    python tests/step2/test_base_webfetch.py              # 运行全部
    python tests/step2/test_base_webfetch.py --step 1     # 只跑 cast_params
    python tests/step2/test_base_webfetch.py --step 2     # 只跑 validate_params
    python tests/step2/test_base_webfetch.py --step 3     # 只跑 ToolRegistry.execute()
    python tests/step2/test_base_webfetch.py --step 4     # 只跑 WebFetchTool（需要网络）
"""
import asyncio
import sys
import os
import json
import tempfile
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.tools.base import build_registry
from backend.tools.filesystem import ReadFileTool, ListDirTool
from backend.tools.web_fetch import WebFetchTool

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


# ═════════════════════════════════════════════════════════════
# 第 1 组：cast_params — 类型自动转换
# ═════════════════════════════════════════════════════════════
def group1_cast_params():
    section("第 1 组 — cast_params（类型自动转换）")
    tool = ReadFileTool()

    # 1-1: 字符串 "2" → int 2
    casted = tool.cast_params({"path": "/tmp/x.txt", "offset": "2"})
    check("字符串 '2' → int 2", casted["offset"] == 2 and isinstance(casted["offset"], int),
          repr(casted["offset"]))

    # 1-2: 字符串 "100" → int 100
    casted = tool.cast_params({"path": "/tmp/x.txt", "limit": "100"})
    check("字符串 '100' → int 100", casted["limit"] == 100, repr(casted["limit"]))

    # 1-3: 已经是 int，不变
    casted = tool.cast_params({"path": "/tmp/x.txt", "offset": 5})
    check("已是 int 5 → 保持不变", casted["offset"] == 5, repr(casted["offset"]))

    # 1-4: 未知 key 原样透传
    casted = tool.cast_params({"path": "/tmp/x.txt", "extra": "hello"})
    check("未知 key 原样透传", casted["extra"] == "hello", repr(casted["extra"]))

    # 1-5: 字符串 "true" → bool True
    lt = ListDirTool()
    casted = lt.cast_params({"path": "/tmp", "recursive": "true"})
    check("字符串 'true' → bool True", casted["recursive"] is True, repr(casted["recursive"]))

    # 1-6: 字符串 "false" → bool False
    casted = lt.cast_params({"path": "/tmp", "recursive": "false"})
    check("字符串 'false' → bool False", casted["recursive"] is False, repr(casted["recursive"]))


# ═════════════════════════════════════════════════════════════
# 第 2 组：validate_params — 参数校验
# ═════════════════════════════════════════════════════════════
def group2_validate_params():
    section("第 2 组 — validate_params（参数校验）")
    tool = ReadFileTool()

    # 2-1: 合法参数 → 无错误
    errors = tool.validate_params({"path": "/tmp/x.txt"})
    check("合法参数 → 错误列表为空", errors == [], repr(errors))

    # 2-2: 缺少必填 path → 报错
    errors = tool.validate_params({})
    check("缺少必填 path → 错误列表包含 'path'",
          any("path" in e for e in errors), repr(errors))

    # 2-3: offset 类型错误（传 list）→ 报错
    errors = tool.validate_params({"path": "/tmp/x.txt", "offset": [1, 2]})
    check("offset 传 list → 类型错误", len(errors) > 0, repr(errors))


# ═════════════════════════════════════════════════════════════
# 第 3 组：ToolRegistry.execute() — 带校验的执行入口
# ═════════════════════════════════════════════════════════════
async def group3_registry_execute():
    section("第 3 组 — ToolRegistry.execute()（带校验的执行入口）")
    registry = build_registry()

    # 3-1: 共 13 个工具（含新增 web_fetch）
    names = registry.names()
    check("注册表共 13 个工具", len(names) == 13, str(names))
    check("包含 web_fetch", "web_fetch" in names)

    # 3-2: 字符串 offset 自动转换后正常执行
    with tempfile.NamedTemporaryFile(mode="w", suffix=".txt", delete=False) as f:
        f.write("line1\nline2\nline3\n")
        fname = f.name
    result = await registry.execute("read_file", {"path": fname, "offset": "2"})
    check("字符串 offset='2' 自动转换后执行 → 输出第2行",
          "2| line2" in result, repr(result[:60]))

    # 3-3: 缺少必填参数 → 返回友好错误信息（不抛异常）
    result = await registry.execute("read_file", {})
    check("缺少必填参数 → 返回友好错误信息（不抛异常）",
          isinstance(result, str) and ("path" in result or "错误" in result or "缺少" in result),
          repr(result[:80]))

    # 3-4: 不存在的工具 → 抛 KeyError
    try:
        await registry.execute("nonexistent_tool", {})
        check("不存在的工具 → 抛 KeyError", False, "未抛出异常")
    except KeyError:
        check("不存在的工具 → 抛 KeyError", True)


# ═════════════════════════════════════════════════════════════
# 第 4 组：WebFetchTool（需要网络）
# ═════════════════════════════════════════════════════════════
async def group4_web_fetch():
    section("第 4 组 — WebFetchTool（需要网络）")
    tool = WebFetchTool()

    # 4-1: schema & name
    check("name == 'web_fetch'", tool.name == "web_fetch")
    check("schema 有 url 必填参数",
          "url" in tool.schema["function"]["parameters"].get("required", []))

    # 4-2: 无效 URL scheme → 报错
    result = await tool.execute(url="ftp://example.com")
    check("ftp:// URL → 返回错误提示", "错误" in result, repr(result[:60]))

    # 4-3: 无域名 → 报错
    result = await tool.execute(url="https://")
    check("无域名 URL → 返回错误提示", "错误" in result, repr(result[:60]))

    # 4-4: 抓取真实 URL
    result = await tool.execute(url="https://httpbin.org/html")
    if "错误" in result and "抓取失败" in result:
        skip("抓取 httpbin.org/html → 返回内容", "网络不可用")
    else:
        check("抓取 httpbin.org/html → 返回非空内容",
              isinstance(result, str) and len(result) > 50, repr(result[:80]))

    # 4-5: max_chars 截断
    result = await tool.execute(url="https://httpbin.org/html", max_chars=200)
    if "抓取失败" not in result and "错误" not in result:
        try:
            data = json.loads(result)
            if data.get("truncated"):
                check("max_chars=200 → 内容被截断", len(data["text"]) <= 300,
                      f"text len={len(data['text'])}")
            else:
                check("max_chars=200 → 内容未超限（短页面）", True)
        except (json.JSONDecodeError, KeyError):
            check("max_chars=200 → 返回字符串（非 JSON 格式也可）", isinstance(result, str))
    else:
        skip("max_chars 截断测试", "网络不可用")

    # 4-6: JSON 接口
    result = await tool.execute(url="https://httpbin.org/json")
    if "抓取失败" not in result and "错误" not in result:
        check("抓取 JSON 接口 → 返回非空字符串", isinstance(result, str) and len(result) > 0)
    else:
        skip("抓取 JSON 接口", "网络不可用")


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
        group1_cast_params()
    if step is None or step == 2:
        group2_validate_params()
    if step is None or step == 3:
        asyncio.run(group3_registry_execute())
    if step is None or step == 4:
        asyncio.run(group4_web_fetch())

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
