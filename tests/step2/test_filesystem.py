"""
Step 2 — 文件系统工具测试
==========================
覆盖：read_file / write_file / edit_file / list_dir / find_files / get_file_tree

运行方式（从项目根目录执行）：
    python tests/step2/test_filesystem.py              # 运行全部
    python tests/step2/test_filesystem.py --step 1     # 只跑 read_file
    python tests/step2/test_filesystem.py --step 2     # 只跑 write_file
    python tests/step2/test_filesystem.py --step 3     # 只跑 edit_file
    python tests/step2/test_filesystem.py --step 4     # 只跑 list_dir
    python tests/step2/test_filesystem.py --step 5     # 只跑 find_files
    python tests/step2/test_filesystem.py --step 6     # 只跑 get_file_tree

分组：
  1 — read_file：行号格式、offset/limit 分页、错误处理
  2 — write_file：写入、父目录创建、覆盖、行数计算
  3 — edit_file：精确替换、模糊匹配、replace_all、错误处理
  4 — list_dir：非递归、递归、跳过 __pycache__、空目录
  5 — find_files：glob 匹配、max_results、无匹配
  6 — get_file_tree：树形输出、隐藏文件、深度控制
"""
import asyncio
import sys
import os
import shutil
import tempfile
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.tools.filesystem import (
    ReadFileTool, WriteFileTool, EditFileTool,
    ListDirTool, FindFilesTool, GetFileTreeTool,
)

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
    print(f"\n{'─' * 55}")
    print(f"  {title}")
    print(f"{'─' * 55}")


# ═════════════════════════════════════════════════════════════
# 第 1 组：read_file
# ═════════════════════════════════════════════════════════════
async def group1_read_file(tmp: Path):
    section("第 1 组 — read_file")
    rt = ReadFileTool()

    f = tmp / "sample.txt"
    f.write_text("line1\nline2\nline3\n", encoding="utf-8")

    # 1-1: 带行号格式 "N| content"
    r = await rt.execute(path=str(f))
    check("读取结果带行号格式（'1| line1'）", "1| line1" in r and "2| line2" in r, repr(r[:60]))

    # 1-2: 末尾显示总行数
    check("末尾显示总行数", "3 行" in r or "3行" in r, repr(r[-50:]))

    # 1-3: offset=2 从第 2 行开始
    r = await rt.execute(path=str(f), offset=2)
    check("offset=2 从第 2 行开始", r.startswith("2| line2"), repr(r[:40]))

    # 1-4: offset=1 limit=2 只读前 2 行
    r = await rt.execute(path=str(f), offset=1, limit=2)
    check("offset=1 limit=2 只读前 2 行", "1| line1" in r and "3| line3" not in r, repr(r[:80]))

    # 1-5: 分页提示（offset=1 limit=2，共 3 行，应提示继续读取）
    check("分页时提示 offset= 继续读取", "offset=3" in r or "继续读取" in r, repr(r[-60:]))

    # 1-6: offset=3 limit=1 精确定位单行
    r = await rt.execute(path=str(f), offset=3, limit=1)
    check("offset=3 limit=1 精确定位单行", "3| line3" in r, repr(r[:40]))

    # 1-7: 文件不存在 → 返回错误字符串
    r = await rt.execute(path=str(tmp / "no_such.txt"))
    check("文件不存在返回错误字符串", "错误" in r, repr(r))

    # 1-8: offset 超过总行数 → 返回错误
    r = await rt.execute(path=str(f), offset=999)
    check("offset 超过总行数返回错误", "错误" in r, repr(r))

    # 1-9: 大文件（3001 行）触发分页提示
    big = tmp / "big.txt"
    big.write_text("\n".join(f"line{i}" for i in range(1, 3002)) + "\n", encoding="utf-8")
    r = await rt.execute(path=str(big))
    check("大文件（3001行）触发分页提示", "继续读取" in r or "offset=" in r, repr(r[-80:]))


# ═════════════════════════════════════════════════════════════
# 第 2 组：write_file
# ═════════════════════════════════════════════════════════════
async def group2_write_file(tmp: Path):
    section("第 2 组 — write_file")
    wt = WriteFileTool()

    # 2-1: 正常写入
    out = tmp / "out.txt"
    r = await wt.execute(path=str(out), content="hello\nworld\n")
    check("正常写入成功", "写入成功" in r and out.exists(), repr(r))

    # 2-2: 自动创建父目录
    nested = tmp / "a" / "b" / "c.txt"
    r = await wt.execute(path=str(nested), content="nested")
    check("自动创建父目录", nested.exists() and "写入成功" in r, repr(r))

    # 2-3: 覆盖写入
    r = await wt.execute(path=str(out), content="new\n")
    check("覆盖写入内容正确", out.read_text() == "new\n", out.read_text())

    # 2-4: 行数计算（末尾有换行）
    r = await wt.execute(path=str(tmp / "cnt.txt"), content="a\nb\nc\n")
    check("行数计算正确（末尾有换行，3行）", "3 行" in r, repr(r))

    # 2-5: 行数计算（末尾无换行）
    r = await wt.execute(path=str(tmp / "cnt2.txt"), content="a\nb\nc")
    check("行数计算正确（末尾无换行，3行）", "3 行" in r, repr(r))


# ═════════════════════════════════════════════════════════════
# 第 3 组：edit_file
# ═════════════════════════════════════════════════════════════
async def group3_edit_file(tmp: Path):
    section("第 3 组 — edit_file")
    et = EditFileTool()

    ef = tmp / "edit.py"
    ef.write_text("def foo():\n    return 1\n\ndef bar():\n    return 2\n", encoding="utf-8")

    # 3-1: 精确替换
    r = await et.execute(path=str(ef), old_str="return 1", new_str="return 42")
    check("精确替换成功", "编辑成功" in r, repr(r))
    check("替换内容正确写入文件", "return 42" in ef.read_text(), ef.read_text()[:60])

    # 3-2: 模糊匹配（行首多余空白）
    ff = tmp / "fuzzy.py"
    ff.write_text("def calc():\n    x = 100\n    return x\n", encoding="utf-8")
    r = await et.execute(
        path=str(ff),
        old_str="  x = 100\n    return x",   # 第一行缩进不同，触发 strip 滑窗匹配
        new_str="    x = 200\n    return x * 2",
    )
    check("模糊匹配（空白差异）成功或返回相似诊断",
          "编辑成功" in r or "相似" in r, repr(r[:100]))

    # 3-3: old_str 不存在 → 返回 difflib 诊断
    r = await et.execute(path=str(ef), old_str="return 999_xyz_not_exist", new_str="x")
    check("未找到时返回诊断信息", "错误" in r or "未找到" in r, repr(r[:100]))

    # 3-4: 多处匹配 → 报错
    dup = tmp / "dup.py"
    dup.write_text("x = 1\nx = 1\n", encoding="utf-8")
    r = await et.execute(path=str(dup), old_str="x = 1", new_str="x = 2")
    check("多处匹配时报错", "多处" in r or "次" in r, repr(r))

    # 3-5: replace_all=True 替换全部
    dup.write_text("x = 1\nx = 1\n", encoding="utf-8")
    r = await et.execute(path=str(dup), old_str="x = 1", new_str="x = 9", replace_all=True)
    check("replace_all=True 替换全部（2处）", dup.read_text().count("x = 9") == 2, dup.read_text())

    # 3-6: 文件不存在 → 报错
    r = await et.execute(path=str(tmp / "missing.py"), old_str="x", new_str="y")
    check("文件不存在时报错", "错误" in r, repr(r))


# ═════════════════════════════════════════════════════════════
# 第 4 组：list_dir
# ═════════════════════════════════════════════════════════════
async def group4_list_dir(tmp: Path):
    section("第 4 组 — list_dir")
    lt = ListDirTool()

    d = tmp / "listme"
    d.mkdir()
    (d / "file1.txt").write_text("a")
    (d / "file2.txt").write_text("b")
    (d / "subdir").mkdir()
    (d / "subdir" / "nested.txt").write_text("x")
    (d / "__pycache__").mkdir()
    (d / "__pycache__" / "skip.pyc").write_text("skip")

    # 4-1: 非递归列出
    r = await lt.execute(path=str(d))
    check("非递归列出包含文件和子目录", "file1.txt" in r and "subdir/" in r, repr(r))

    # 4-2: 递归列出包含子文件
    r = await lt.execute(path=str(d), recursive=True)
    check("递归列出包含子文件", "nested.txt" in r, repr(r))

    # 4-3: 递归时跳过 __pycache__
    check("递归时跳过 __pycache__", "__pycache__" not in r, repr(r))

    # 4-4: 路径不存在 → 报错
    r = await lt.execute(path=str(tmp / "no_dir"))
    check("路径不存在时报错", "错误" in r, repr(r))

    # 4-5: 空目录
    empty = tmp / "empty"
    empty.mkdir()
    r = await lt.execute(path=str(empty))
    check("空目录返回提示", "空" in r, repr(r))


# ═════════════════════════════════════════════════════════════
# 第 5 组：find_files
# ═════════════════════════════════════════════════════════════
async def group5_find_files(tmp: Path):
    section("第 5 组 — find_files")
    ff = FindFilesTool()

    d = tmp / "findme"
    d.mkdir()
    (d / "a.py").write_text("# py")
    (d / "b.py").write_text("# py")
    (d / "c.txt").write_text("# txt")
    (d / "sub").mkdir()
    (d / "sub" / "d.py").write_text("# py")
    (d / "__pycache__").mkdir()
    (d / "__pycache__" / "e.py").write_text("# skip")

    # 5-1: 找到 *.py（含子目录，跳过 __pycache__）
    r = await ff.execute(pattern="*.py", path=str(d))
    check("找到 *.py 文件（含子目录）", "a.py" in r and "d.py" in r, repr(r))
    check("跳过 __pycache__ 中的文件", "e.py" not in r, repr(r))

    # 5-2: 找到 *.txt
    r = await ff.execute(pattern="*.txt", path=str(d))
    check("找到 *.txt 文件", "c.txt" in r, repr(r))

    # 5-3: 无匹配 → 返回提示
    r = await ff.execute(pattern="*.go", path=str(d))
    check("无匹配时返回提示", "未找到" in r, repr(r))

    # 5-4: max_results 限制
    r = await ff.execute(pattern="*.py", path=str(d), max_results=2)
    check("max_results=2 限制结果数", r.count(".py") <= 2, repr(r))


# ═════════════════════════════════════════════════════════════
# 第 6 组：get_file_tree
# ═════════════════════════════════════════════════════════════
async def group6_get_file_tree(tmp: Path):
    section("第 6 组 — get_file_tree")
    gft = GetFileTreeTool()

    d = tmp / "treeme"
    d.mkdir()
    (d / "main.py").write_text("# main")
    (d / ".hidden").write_text("# hidden")
    (d / "pkg").mkdir()
    (d / "pkg" / "util.py").write_text("# util")
    (d / "__pycache__").mkdir()
    (d / "__pycache__" / "skip.pyc").write_text("skip")

    # 6-1: 包含关键文件和目录
    r = await gft.execute(path=str(d))
    check("树形输出包含 main.py", "main.py" in r, repr(r))
    check("树形输出包含 pkg/", "pkg" in r, repr(r))

    # 6-2: 跳过 __pycache__
    check("跳过 __pycache__", "__pycache__" not in r, repr(r))

    # 6-3: 默认不显示隐藏文件
    check("默认不显示隐藏文件（.hidden）", ".hidden" not in r, repr(r))

    # 6-4: show_hidden=True 显示隐藏文件
    r2 = await gft.execute(path=str(d), show_hidden=True)
    check("show_hidden=True 显示隐藏文件", ".hidden" in r2, repr(r2))

    # 6-5: 包含树形符号
    check("包含树形符号（──）", "──" in r, repr(r))

    # 6-6: max_depth=1 只显示一层
    r3 = await gft.execute(path=str(d), max_depth=1)
    check("max_depth=1 不显示 pkg 内部文件", "util.py" not in r3, repr(r3))

    # 6-7: 路径不存在 → 报错
    r = await gft.execute(path=str(tmp / "no_tree"))
    check("路径不存在时报错", "错误" in r, repr(r))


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

    tmpdir = tempfile.mkdtemp(prefix="ccmin_fs_")
    print(f"临时目录：{tmpdir}")
    tmp = Path(tmpdir)

    async def run_all():
        if step is None or step == 1:
            await group1_read_file(tmp)
        if step is None or step == 2:
            await group2_write_file(tmp)
        if step is None or step == 3:
            await group3_edit_file(tmp)
        if step is None or step == 4:
            await group4_list_dir(tmp)
        if step is None or step == 5:
            await group5_find_files(tmp)
        if step is None or step == 6:
            await group6_get_file_tree(tmp)

    try:
        asyncio.run(run_all())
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
