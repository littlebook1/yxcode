"""
Step 2 — 代码搜索 & Python 执行工具测试（search_code / execute_python / run_tests）
====================================================================================
运行方式（从项目根目录执行）：
    python tests/step2/test_exec.py              # 运行全部
    python tests/step2/test_exec.py --step 1     # 只跑 search_code
    python tests/step2/test_exec.py --step 2     # 只跑 execute_python
    python tests/step2/test_exec.py --step 3     # 只跑 run_tests
"""
import asyncio
import sys
import os
import tempfile
import shutil
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.tools.search import SearchCodeTool
from backend.tools.python_exec import ExecutePythonTool, RunTestsTool

CCMIN_PYTHON = "/work/yxzhang26_private/anaconda3/envs/ccmin/bin/python"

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
    print(f"\n{'─' * 55}")
    print(f"  {title}")
    print(f"{'─' * 55}")


# ═════════════════════════════════════════════════════════════
# 第 1 组：search_code — grep 搜索
# ═════════════════════════════════════════════════════════════
async def group1_search_code(tmp: Path):
    section("第 1 组 — search_code")
    sc = SearchCodeTool()

    # 准备测试文件
    (tmp / "main.py").write_text(
        "def hello_world():\n    print('Hello World')\n\nclass MyClass:\n    pass\n",
        encoding="utf-8",
    )
    (tmp / "utils.py").write_text(
        "import os\nHELLO = 'hello'\n# TODO: fix this\n",
        encoding="utf-8",
    )
    (tmp / "README.md").write_text("# Hello World\n", encoding="utf-8")
    sub = tmp / "subdir"; sub.mkdir()
    (sub / "sub.py").write_text("def sub_func():\n    return 42\n", encoding="utf-8")
    pycache = tmp / "__pycache__"; pycache.mkdir()
    (pycache / "fake.pyc").write_text("HELLO_WORLD_HIDDEN", encoding="utf-8")

    # 1-1: 普通字符串搜索
    result = await sc.execute(pattern="hello_world", path=str(tmp))
    check("普通字符串搜索 → 找到 main.py 中的 hello_world", "main.py" in result, repr(result[:80]))

    # 1-2: 正则表达式搜索
    result = await sc.execute(pattern=r"def \w+\(", path=str(tmp))
    check("正则搜索 def \\w+( → 找到函数定义",
          "def hello_world(" in result or "def sub_func(" in result, repr(result[:80]))

    # 1-3: 大小写不敏感
    result = await sc.execute(pattern="hello world", path=str(tmp), case_sensitive=False)
    check("大小写不敏感 → 匹配 'Hello World'",
          "main.py" in result or "README.md" in result, repr(result[:80]))

    # 1-4: 大小写敏感，小写不匹配首字母大写
    result = await sc.execute(pattern="hello world", path=str(tmp), case_sensitive=True)
    check("大小写敏感 → 'hello world' 不匹配 'Hello World'",
          "main.py" not in result or "未找到" in result, repr(result[:80]))

    # 1-5: file_glob 过滤，只搜 *.py
    result = await sc.execute(pattern="Hello World", path=str(tmp), file_glob="*.py")
    check("file_glob=*.py → 不包含 README.md", "README.md" not in result, repr(result[:80]))

    # 1-6: file_glob 过滤，只搜 *.md
    result = await sc.execute(pattern="Hello World", path=str(tmp), file_glob="*.md")
    check("file_glob=*.md → 找到 README.md", "README.md" in result, repr(result[:80]))

    # 1-7: 无匹配
    result = await sc.execute(pattern="this_xyz_does_not_exist_12345", path=str(tmp))
    check("无匹配 → 返回未找到提示", "未找到" in result, repr(result))

    # 1-8: 自动跳过 __pycache__
    result = await sc.execute(pattern="HELLO_WORLD_HIDDEN", path=str(tmp))
    check("自动跳过 __pycache__ → 找不到 HELLO_WORLD_HIDDEN", "未找到" in result, repr(result))

    # 1-9: 递归搜索子目录
    result = await sc.execute(pattern="sub_func", path=str(tmp))
    check("递归搜索 → 找到 subdir/sub.py 中的 sub_func", "sub.py" in result, repr(result[:80]))

    # 1-10: 无效正则
    result = await sc.execute(pattern="[invalid(", path=str(tmp))
    check("无效正则 → 返回错误提示", "[错误]" in result or "错误" in result, repr(result[:80]))

    # 1-11: 路径不存在
    result = await sc.execute(pattern="anything", path="/nonexistent/path/xyz")
    check("路径不存在 → 返回错误提示", "[错误]" in result or "错误" in result, repr(result[:80]))


# ═════════════════════════════════════════════════════════════
# 第 2 组：execute_python — 执行代码片段 & 文件
# ═════════════════════════════════════════════════════════════
async def group2_execute_python(tmp: Path):
    section("第 2 组 — execute_python")
    ep = ExecutePythonTool()

    # 2-1: 执行简单代码，捕获 stdout
    result = await ep.execute(code="print('hello ccmin')", python_path=CCMIN_PYTHON)
    check("执行 print('hello ccmin') → 输出包含 hello ccmin", "hello ccmin" in result, repr(result[:60]))

    # 2-2: 多行代码
    result = await ep.execute(code="x = 1 + 1\nprint(f'result={x}')", python_path=CCMIN_PYTHON)
    check("多行代码 → 输出 result=2", "result=2" in result, repr(result[:60]))

    # 2-3: 捕获 stderr
    result = await ep.execute(
        code="import sys; sys.stderr.write('err_msg\\n')",
        python_path=CCMIN_PYTHON,
    )
    check("stderr 输出 → 被捕获并包含在结果中", "err_msg" in result, repr(result[:80]))

    # 2-4: 执行 .py 文件
    script = tmp / "hello.py"
    script.write_text("print('from file')\n", encoding="utf-8")
    result = await ep.execute(file=str(script), python_path=CCMIN_PYTHON)
    check("执行 .py 文件 → 输出 from file", "from file" in result, repr(result[:60]))

    # 2-5: 超时场景
    result = await ep.execute(code="import time; time.sleep(60)", python_path=CCMIN_PYTHON, timeout=2)
    check("超时 → 返回超时提示", "超时" in result or "timeout" in result.lower(), repr(result[:60]))

    # 2-6: 使用指定 Python 解释器
    result = await ep.execute(code="import sys; print(sys.executable)", python_path=CCMIN_PYTHON)
    check("指定 python_path → 输出路径包含 ccmin", "ccmin" in result, repr(result[:80]))

    # 2-7: 运行时异常，输出 Traceback
    result = await ep.execute(code="raise ValueError('boom')", python_path=CCMIN_PYTHON)
    check("运行时异常 → 输出包含 ValueError", "ValueError" in result or "boom" in result, repr(result[:80]))

    # 2-8: 既无 code 也无 file → 报错
    result = await ep.execute(python_path=CCMIN_PYTHON)
    check("无 code 无 file → 返回错误提示", "错误" in result or "[错误]" in result, repr(result[:60]))

    # 2-9: 同时提供 code 和 file → 报错
    result = await ep.execute(code="print('x')", file=str(script), python_path=CCMIN_PYTHON)
    check("同时提供 code 和 file → 返回错误提示", "错误" in result or "[错误]" in result, repr(result[:60]))

    # 2-10: 文件不存在 → 报错
    result = await ep.execute(file="/nonexistent/script.py", python_path=CCMIN_PYTHON)
    check("文件不存在 → 返回错误提示", "错误" in result or "[错误]" in result, repr(result[:60]))


# ═════════════════════════════════════════════════════════════
# 第 3 组：run_tests — 运行 pytest
# ═════════════════════════════════════════════════════════════
async def group3_run_tests(tmp: Path):
    section("第 3 组 — run_tests")
    rt = RunTestsTool()

    # 3-1: 全部通过的测试文件
    passing = tmp / "test_pass.py"
    passing.write_text(
        "def test_addition():\n    assert 1 + 1 == 2\n\n"
        "def test_string():\n    assert 'hello'.upper() == 'HELLO'\n",
        encoding="utf-8",
    )
    result = await rt.execute(path=str(passing), python_path=CCMIN_PYTHON)
    check("全部通过的测试 → 输出包含 passed", "passed" in result.lower(), repr(result[-80:]))

    # 3-2: 包含失败用例
    failing = tmp / "test_fail.py"
    failing.write_text("def test_always_fail():\n    assert 1 == 2\n", encoding="utf-8")
    result = await rt.execute(path=str(failing), python_path=CCMIN_PYTHON)
    check("含失败用例 → 输出包含 failed", "failed" in result.lower() or "FAILED" in result,
          repr(result[-80:]))

    # 3-3: 使用 -v 参数
    verbose = tmp / "test_verbose.py"
    verbose.write_text("def test_ok():\n    pass\n", encoding="utf-8")
    result = await rt.execute(path=str(verbose), python_path=CCMIN_PYTHON, args="-v")
    check("-v 参数 → 输出包含 PASSED", "PASSED" in result or "passed" in result.lower(),
          repr(result[-80:]))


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

    tmpdir = tempfile.mkdtemp(prefix="ccmin_exec_")
    tmp = Path(tmpdir)
    print(f"临时目录：{tmpdir}")

    try:
        groups = {
            1: group1_search_code,
            2: group2_execute_python,
            3: group3_run_tests,
        }
        if step is None:
            for fn in groups.values():
                asyncio.run(fn(tmp))
        elif step in groups:
            asyncio.run(groups[step](tmp))
        else:
            print(f"未知 step={step}，可选 1-3")
            sys.exit(1)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)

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
