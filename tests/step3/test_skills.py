"""
Step 3 — Skills 管理测试
运行方式：
    python tests/step3/test_skills.py              # 运行全部
    python tests/step3/test_skills.py --step 1     # 只跑第 1 组
    python tests/step3/test_skills.py --step 2     # 只跑第 2 组
    python tests/step3/test_skills.py --step 3     # 只跑第 3 组
    python tests/step3/test_skills.py --step 4     # 只跑第 4 组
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

# ═══ 第 1 组：初始化和模板加载 ═══
def group1_init_and_load():
    section("第 1 组 — 初始化和模板加载")

    # 测试 1：正常初始化
    try:
        manager = SkillManager(skills_dirs="/work/yxzhang26_private/projects/cc_minimalist/backend/skills")
        check("初始化 SkillManager", True, f"加载了 {len(manager._skills_cache)} 个 skills")
    except Exception as e:
        check("初始化 SkillManager", False, str(e))
        return

    # 测试 2：检查是否加载了 5 个内置 skills
    expected_skills = {"review", "explain", "test", "refactor", "reason"}
    loaded_skills = set(manager._skills_cache.keys())
    check("加载 5 个内置 skills", loaded_skills == expected_skills,
          f"预期 {expected_skills}, 实际 {loaded_skills}")

    # 测试 3：检查 review skill 的元数据
    if "review" in manager._skills_cache:
        review = manager._skills_cache["review"]
        has_name = review["name"] == "review"
        has_desc = len(review["description"]) > 0
        has_template = len(review["template"]) > 0
        check("review skill 元数据完整", has_name and has_desc and has_template,
              f"name={has_name}, desc={has_desc}, template={has_template}")
    else:
        check("review skill 元数据完整", False, "review skill 未加载")

    # 测试 4：检查模板是否包含变量占位符
    if "review" in manager._skills_cache:
        template = manager._skills_cache["review"]["template"]
        has_user_extra = "{user_extra}" in template
        has_current_file = "{current_file}" in template
        has_file_content = "{file_content}" in template
        check("模板包含必要的变量占位符",
              has_user_extra and has_current_file and has_file_content,
              f"user_extra={has_user_extra}, current_file={has_current_file}, file_content={has_file_content}")
    else:
        check("模板包含必要的变量占位符", False, "review skill 未加载")

    # 测试 5：list_skills() 返回正确
    skills_list = manager.list_skills()
    check("list_skills() 返回 5 个 skills", len(skills_list) == 5,
          f"返回了 {len(skills_list)} 个")

    # 测试 6：list_skills() 返回的每个 skill 有必要字段
    if skills_list:
        first_skill = skills_list[0]
        has_fields = all(k in first_skill for k in ["name", "description", "path"])
        check("list_skills() 返回的 skill 包含必要字段", has_fields,
              f"字段: {list(first_skill.keys())}")
    else:
        check("list_skills() 返回的 skill 包含必要字段", False, "skills_list 为空")

# ═══ 第 2 组：命令识别和解析 ═══
def group2_command_parsing():
    section("第 2 组 — 命令识别和解析")

    manager = SkillManager(skills_dirs="/work/yxzhang26_private/projects/cc_minimalist/backend/skills")

    # 测试 7：识别 /review 命令
    check("识别 /review 命令", manager.is_skill_command("/review"), "")

    # 测试 8：识别 /explain 命令
    check("识别 /explain 命令", manager.is_skill_command("/explain"), "")

    # 测试 9：不识别普通消息
    check("不识别普通消息", not manager.is_skill_command("请帮我写代码"), "")

    # 测试 10：解析 /review（无附加内容）
    skill_name, user_extra = manager.parse_command("/review")
    check("解析 /review（无附加内容）",
          skill_name == "review" and user_extra == "",
          f"skill_name={skill_name}, user_extra={repr(user_extra)}")

    # 测试 11：解析 /review 重点关注性能
    skill_name, user_extra = manager.parse_command("/review 重点关注性能")
    check("解析 /review 重点关注性能",
          skill_name == "review" and user_extra == "重点关注性能",
          f"skill_name={skill_name}, user_extra={repr(user_extra)}")

    # 测试 12：解析 /test 生成边界测试
    skill_name, user_extra = manager.parse_command("/test 生成边界测试")
    check("解析 /test 生成边界测试",
          skill_name == "test" and user_extra == "生成边界测试",
          f"skill_name={skill_name}, user_extra={repr(user_extra)}")

    # 测试 13：解析带前导空格的命令
    skill_name, user_extra = manager.parse_command("  /refactor  ")
    check("解析带前导空格的命令",
          skill_name == "refactor" and user_extra == "",
          f"skill_name={skill_name}, user_extra={repr(user_extra)}")

# ═══ 第 3 组：模板展开 ═══
def group3_template_expansion():
    section("第 3 组 — 模板展开")

    manager = SkillManager(skills_dirs="/work/yxzhang26_private/projects/cc_minimalist/backend/skills")

    # 测试 14：展开 review skill（完整参数）
    expanded = manager.expand(
        skill_name="review",
        user_extra="重点关注性能",
        current_file="/path/to/test.py",
        file_content="def foo(): pass"
    )
    has_user_extra = "重点关注性能" in expanded
    has_file_path = "/path/to/test.py" in expanded
    has_file_content = "def foo(): pass" in expanded
    check("展开 review skill（完整参数）",
          has_user_extra and has_file_path and has_file_content,
          f"user_extra={has_user_extra}, file_path={has_file_path}, content={has_file_content}")

    # 测试 15：展开 explain skill（无 user_extra）
    expanded = manager.expand(
        skill_name="explain",
        current_file="/path/to/module.py",
        file_content="class MyClass: pass"
    )
    has_file_path = "/path/to/module.py" in expanded
    has_file_content = "class MyClass: pass" in expanded
    no_placeholder = "{user_extra}" not in expanded  # 应该被替换为空字符串
    check("展开 explain skill（无 user_extra）",
          has_file_path and has_file_content and no_placeholder,
          f"file_path={has_file_path}, content={has_file_content}, no_placeholder={no_placeholder}")

    # 测试 16：展开 test skill（无文件内容）
    expanded = manager.expand(
        skill_name="test",
        user_extra="生成边界测试",
        current_file="/path/to/func.py"
    )
    has_user_extra = "生成边界测试" in expanded
    has_fallback = "(无文件内容)" in expanded or "file_content" in expanded
    check("展开 test skill（无文件内容）",
          has_user_extra and has_fallback,
          f"user_extra={has_user_extra}, fallback={has_fallback}")

    # 测试 17：展开 refactor skill（所有参数为 None）
    expanded = manager.expand(skill_name="refactor")
    is_valid = len(expanded) > 0 and ("重构" in expanded or "代码" in expanded)
    check("展开 refactor skill（所有参数为 None）", is_valid,
          f"长度={len(expanded)}, 包含重构/代码={is_valid}")

# ═══ 第 4 组：错误处理和兜底 ═══
def group4_error_handling():
    section("第 4 组 — 错误处理和兜底")

    manager = SkillManager(skills_dirs="/work/yxzhang26_private/projects/cc_minimalist/backend/skills")

    # 测试 18：不存在的 skill
    expanded = manager.expand(skill_name="nonexistent")
    is_error_msg = "不存在" in expanded or "Skill" in expanded
    has_available_list = any(name in expanded for name in ["review", "explain", "test", "refactor", "reason"])
    check("不存在的 skill 返回友好提示",
          is_error_msg and has_available_list,
          f"error_msg={is_error_msg}, has_list={has_available_list}")

    # 测试 19：空 skill_name
    expanded = manager.expand(skill_name="")
    is_error_msg = len(expanded) > 0
    check("空 skill_name 返回错误提示", is_error_msg,
          f"返回了 {len(expanded)} 字符")

    # 测试 20：reload() 方法
    try:
        manager.reload()
        skills_after_reload = len(manager._skills_cache)
        check("reload() 方法正常工作", skills_after_reload == 5,
              f"重新加载后有 {skills_after_reload} 个 skills")
    except Exception as e:
        check("reload() 方法正常工作", False, str(e))

    # 测试 21：不存在的 skills_dir
    try:
        manager_bad = SkillManager(skills_dirs="/nonexistent/path")
        check("不存在的 skills_dir 不崩溃", True,
              f"加载了 {len(manager_bad._skills_cache)} 个 skills")
    except Exception as e:
        check("不存在的 skills_dir 不崩溃", False, str(e))

def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--step", type=int, help="只运行指定组的测试 (1-4)")
    args = parser.parse_args()

    if args.step == 1:
        group1_init_and_load()
    elif args.step == 2:
        group2_command_parsing()
    elif args.step == 3:
        group3_template_expansion()
    elif args.step == 4:
        group4_error_handling()
    else:
        group1_init_and_load()
        group2_command_parsing()
        group3_template_expansion()
        group4_error_handling()

    # 汇总结果
    passed = sum(1 for _, ok, _ in _results if ok)
    total = len(_results)
    print(f"\n{'═' * 60}")
    print(f"测试结果：{passed}/{total} 通过")
    if passed == total:
        print("✓ 所有测试通过")
    else:
        print(f"✗ {total - passed} 个测试失败")
        print("\n失败的测试：")
        for desc, ok, detail in _results:
            if not ok:
                print(f"  - {desc}" + (f": {detail}" if detail else ""))
    print(f"{'═' * 60}")

if __name__ == "__main__":
    main()
