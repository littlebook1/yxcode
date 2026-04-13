"""
Step 2 — ShellExecTool + CondaOpsTool 测试
==========================================
运行方式（从项目根目录执行）：
    python tests/step2/test_shell_conda.py              # 运行全部
    python tests/step2/test_shell_conda.py --step 1     # 只跑 shell_exec 基本功能
    python tests/step2/test_shell_conda.py --step 2     # 只跑 shell_exec 安全过滤
    python tests/step2/test_shell_conda.py --step 3     # 只跑 conda_ops

分组：
  1 — shell_exec：基本命令、管道、超时、环境变量
  2 — shell_exec：安全过滤（危险命令拦截）
  3 — conda_ops：conda 环境查询与包管理
"""
import asyncio
import sys
import os

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.tools.shell_exec import ShellExecTool
from backend.tools.conda_ops import CondaOpsTool

PYTHON_BIN = "/work/yxzhang26_private/anaconda3/envs/ccmin/bin/python"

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
# 第 1 组：shell_exec 基本功能
# ═════════════════════════════════════════════════════════════
async def group1_shell_basic():
    section("第 1 组 — shell_exec 基本功能")
    sh = ShellExecTool()

    # 1-1: schema 结构
    s = sh.schema
    check("schema 结构正确（type/function/name）",
          s["type"] == "function" and s["function"]["name"] == "shell_exec")

    # 1-2: echo 命令
    r = await sh.execute(command="echo hello_ccmin")
    check("echo 命令输出正确", "hello_ccmin" in r, repr(r[:40]))

    # 1-3: pwd 返回绝对路径
    r = await sh.execute(command="pwd")
    check("pwd 返回绝对路径", r.strip().startswith("/"), repr(r[:40]))

    # 1-4: 管道命令
    r = await sh.execute(command='echo "hello world" | grep hello')
    check("管道命令正常执行", "hello" in r, repr(r[:40]))

    # 1-5: 多命令串联（&&）
    r = await sh.execute(command="cd /tmp && pwd")
    check("多命令串联（&&）", "/tmp" in r, repr(r[:40]))

    # 1-6: 捕获 stderr
    r = await sh.execute(command="ls /nonexistent_path_xyz_ccmin")
    check("stderr 被捕获", "[stderr]:" in r or "[exit code:" in r, repr(r[:60]))

    # 1-7: 非零退出码
    r = await sh.execute(command="false")
    check("非零退出码显示 [exit code: 1]", "[exit code: 1]" in r, repr(r))

    # 1-8: 超时
    r = await sh.execute(command="sleep 100", timeout=1)
    check("超时后返回 [timeout] 提示", "[timeout]" in r, repr(r[:60]))

    # 1-9: 指定工作目录
    r = await sh.execute(command="pwd", working_dir="/tmp")
    check("working_dir=/tmp 生效", "/tmp" in r, repr(r[:40]))

    # 1-10: 环境变量传递
    r = await sh.execute(command="echo $MY_VAR", env={"MY_VAR": "ccmin_test_value"})
    check("自定义环境变量传递正确", "ccmin_test_value" in r, repr(r[:40]))

    # 1-11: 重定向（写文件后读回）
    r = await sh.execute(command="echo ccmin_redir > /tmp/ccmin_redir.txt && cat /tmp/ccmin_redir.txt")
    check("重定向写文件后读回", "ccmin_redir" in r, repr(r[:40]))

    # 1-12: Python 版本查询
    r = await sh.execute(command=f"{PYTHON_BIN} --version")
    check("Python 版本查询", "Python" in r or "python" in r.lower(), repr(r[:40]))


# ═════════════════════════════════════════════════════════════
# 第 2 组：shell_exec 安全过滤
# ═════════════════════════════════════════════════════════════
async def group2_shell_security():
    section("第 2 组 — shell_exec 安全过滤")
    sh = ShellExecTool()

    # 2-1: rm -rf 被拦截
    r = await sh.execute(command="rm -rf /tmp/some_dir")
    check("rm -rf 被拦截", "[blocked]" in r, repr(r[:60]))

    # 2-2: rm -rf / 被拦截
    r = await sh.execute(command="rm -rf /")
    check("rm -rf / 被拦截", "[blocked]" in r, repr(r[:60]))

    # 2-3: shutdown 被拦截
    r = await sh.execute(command="shutdown now")
    check("shutdown 被拦截", "[blocked]" in r, repr(r[:60]))

    # 2-4: reboot 被拦截
    r = await sh.execute(command="reboot")
    check("reboot 被拦截", "[blocked]" in r, repr(r[:60]))

    # 2-5: fork bomb 被拦截
    r = await sh.execute(command=":(){:|:&};:")
    check("fork bomb 被拦截", "[blocked]" in r, repr(r[:60]))

    # 2-6: mkfs 被拦截
    r = await sh.execute(command="mkfs.ext4 /dev/sda")
    check("mkfs 被拦截", "[blocked]" in r, repr(r[:60]))

    # 2-7: dd if= 被拦截
    r = await sh.execute(command="dd if=/dev/zero of=/dev/sda")
    check("dd if= 被拦截", "[blocked]" in r, repr(r[:60]))

    # 2-8: 普通 rm（不含 -rf）不被拦截
    r = await sh.execute(command="rm /tmp/ccmin_redir.txt")
    check("普通 rm（不含 -rf）不被拦截", "[blocked]" not in r, repr(r[:40]))

    # 2-9: _guard 白盒：安全命令返回 None
    result = sh._guard("echo hello")
    check("_guard('echo hello') 返回 None（通过）", result is None, repr(result))

    # 2-10: _guard 白盒：危险命令返回错误字符串
    result = sh._guard("rm -rf /tmp/x")
    check("_guard('rm -rf /tmp/x') 返回 [blocked] 字符串", result is not None and "[blocked]" in result,
          repr(result[:60]))


# ═════════════════════════════════════════════════════════════
# 第 3 组：conda_ops
# ═════════════════════════════════════════════════════════════
async def group3_conda_ops():
    section("第 3 组 — conda_ops")
    co = CondaOpsTool()

    # 3-1: schema 结构
    s = co.schema
    check("schema 结构正确（type/function/name）",
          s["type"] == "function" and s["function"]["name"] == "conda_ops")
    check("schema 包含 env_name 参数", "env_name" in s["function"]["parameters"]["properties"])

    # 3-2: conda info
    r = await co.execute(command="info")
    check("conda info 返回 conda 相关信息",
          "conda" in r.lower() or "environment" in r.lower(), repr(r[:80]))

    # 3-3: conda env list
    r = await co.execute(command="env list")
    check("conda env list 包含 base 或 ccmin", "base" in r or "ccmin" in r, repr(r[:80]))

    # 3-4: conda info --envs
    r = await co.execute(command="info --envs")
    check("conda info --envs 包含 ccmin 环境", "ccmin" in r or "base" in r, repr(r[:80]))

    # 3-5: conda list -n ccmin 包含 python
    r = await co.execute(command="list -n ccmin")
    check("conda list -n ccmin 包含 python", "python" in r.lower(), repr(r[:80]))

    # 3-6: env_name 参数 + list openai
    r = await co.execute(command="list openai", env_name="ccmin")
    check("env_name=ccmin + list openai → 找到 openai", "openai" in r.lower(), repr(r[:80]))

    # 3-7: env_name 参数 + list fastapi
    r = await co.execute(command="list fastapi", env_name="ccmin")
    check("env_name=ccmin + list fastapi → 找到 fastapi", "fastapi" in r.lower(), repr(r[:80]))

    # 3-8: 白盒：_needs_conda_run
    from backend.tools.conda_ops import _needs_conda_run
    check("_needs_conda_run('install numpy') == True", _needs_conda_run("install numpy") is True)
    check("_needs_conda_run('env list') == False", _needs_conda_run("env list") is False)
    check("_needs_conda_run('info') == False", _needs_conda_run("info") is False)

    # 3-9: 白盒：_inject_noninteractive
    from backend.tools.conda_ops import _inject_noninteractive
    r2 = _inject_noninteractive("install numpy")
    check("_inject_noninteractive 自动注入 -y", "-y" in r2, repr(r2))
    r3 = _inject_noninteractive("install numpy -y")
    check("_inject_noninteractive 不重复注入 -y", r3.count("-y") == 1, repr(r3))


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

    async def run_all():
        if step is None or step == 1:
            await group1_shell_basic()
        if step is None or step == 2:
            await group2_shell_security()
        if step is None or step == 3:
            await group3_conda_ops()

    asyncio.run(run_all())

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
