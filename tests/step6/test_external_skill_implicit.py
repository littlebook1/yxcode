"""
Step 6 — 外部 Skill 隐式调用测试
运行方式：
    python tests/step6/test_external_skill_implicit.py
"""
import sys
import os

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.agent.skills import SkillManager

_results = []

def check(desc, ok, detail=""):
    _results.append((desc, ok, detail))
    status = "PASS" if ok else "FAIL"
    print(f"  [{status}] {desc}" + (f"  →  {detail}" if detail else ""))

def section(title):
    print(f"\n{'─' * 60}\n  {title}\n{'─' * 60}")


def test_external_skill_keywords_loading():
    """测试外部 skill 的 keywords 字段是否正确加载"""
    section("第 1 组 — 外部 Skill Keywords 加载")

    # 加载 skills（包含外部目录）
    skills_dirs = [
        "backend/skills",
        "/work/yxzhang26_private/projects/yxzhang_skill/yxzhang26"
    ]
    manager = SkillManager(skills_dirs)

    # 检查 yxzhang26 skill 是否加载
    skills = manager.list_skills()
    skill_names = [s["name"] for s in skills]
    check("yxzhang26 skill 已加载", "yxzhang26" in skill_names, f"已加载: {skill_names}")

    # 检查 keywords 字段
    if "SKILL" in manager._skills_cache:
        skill_data = manager._skills_cache["SKILL"]
        keywords = skill_data.get("keywords", [])
        check("keywords 字段存在", len(keywords) > 0, f"共 {len(keywords)} 个关键词")
        check("包含'张轶鑫'关键词", "张轶鑫" in keywords, f"前5个: {keywords[:5]}")
        check("包含'kjwx_es'关键词", "kjwx_es" in keywords)
    else:
        check("SKILL.md 加载失败", False, "未找到 SKILL 缓存")


def test_implicit_trigger():
    """测试隐式调用是否能正确触发"""
    section("第 2 组 — 隐式调用触发测试")

    skills_dirs = [
        "backend/skills",
        "/work/yxzhang26_private/projects/yxzhang_skill/yxzhang26"
    ]
    manager = SkillManager(skills_dirs)

    # 调试：打印所有 skills 的 keywords
    print("\n  [调试] 所有 skills 的 keywords:")
    for cache_key, skill_data in manager._skills_cache.items():
        name = skill_data.get("name", cache_key)
        keywords = skill_data.get("keywords", [])
        if keywords:
            print(f"    {cache_key} (name={name}): {keywords[:3]}...")

    # 测试用例：(用户消息, 预期触发的 skill)
    test_cases = [
        ("张轶鑫的项目有哪些？", "yxzhang26"),
        ("kjwx_es 怎么部署？", "yxzhang26"),
        ("文献检索服务报错了", "yxzhang26"),
        ("帮我 review 这段代码", "review"),  # 内置 skill 仍然有效
        ("这是什么意思？", None),  # 不触发任何 skill
    ]

    for msg, expected in test_cases:
        result = manager.match_intent(msg)
        ok = result == expected
        check(f"'{msg[:20]}...' → {expected}", ok, f"实际: {result}")


def test_builtin_skills_still_work():
    """测试内置 skills 的隐式调用是否仍然有效"""
    section("第 3 组 — 内置 Skills 兼容性测试")

    manager = SkillManager("backend/skills")

    test_cases = [
        ("帮我 review 一下代码", "review"),
        ("解释一下这段代码", "explain"),
        ("生成测试用例", "test"),
        ("重构建议", "refactor"),
        ("深度推理", "reason"),
    ]

    for msg, expected in test_cases:
        result = manager.match_intent(msg)
        ok = result == expected
        check(f"'{msg}' → {expected}", ok, f"实际: {result}")


def main():
    print("\n" + "=" * 60)
    print("  Step 6 — 外部 Skill 隐式调用测试")
    print("=" * 60)

    test_external_skill_keywords_loading()
    test_implicit_trigger()
    test_builtin_skills_still_work()

    # 汇总
    passed = sum(1 for _, ok, _ in _results if ok)
    total = len(_results)
    print(f"\n{'=' * 60}")
    print(f"  测试结果：{passed}/{total} 通过 ({passed*100//total if total else 0}%)")
    print("=" * 60)

    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
