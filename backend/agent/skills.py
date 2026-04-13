"""Skills manager for /skill command parsing and template expansion."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Optional


class SkillManager:
    """
    Manages skill templates and command parsing.

    Skills are markdown files with YAML frontmatter that define reusable prompts.
    Users invoke them with /skill-name syntax, or the LLM can suggest them implicitly.

    Supports multiple skill directories (built-in + user-defined).
    """

    def __init__(self, skills_dirs: "str | list[str]" = "backend/skills"):
        """
        Initialize SkillManager.

        Args:
            skills_dirs: Directory or list of directories containing skill template files (.md).
                         Later directories override earlier ones on name conflict.
        """
        if isinstance(skills_dirs, str):
            skills_dirs = [skills_dirs]
        self.skills_dirs = [Path(d) for d in skills_dirs]
        self._skills_cache = {}
        self._load_skills()

    def _load_skills(self):
        """Load all skill templates from all skills directories (later dirs override earlier)."""
        for skills_dir in self.skills_dirs:
            if not skills_dir.exists():
                continue
            for skill_file in sorted(skills_dir.glob("*.md")):
                skill_name = skill_file.stem
                try:
                    content = skill_file.read_text(encoding="utf-8")
                    metadata, template = self._parse_template(content)
                    # Extract keywords from frontmatter (comma-separated string or list)
                    keywords_raw = metadata.get("keywords", "")
                    keywords = []
                    if isinstance(keywords_raw, str):
                        keywords = [k.strip() for k in keywords_raw.split(",") if k.strip()]
                    elif isinstance(keywords_raw, list):
                        keywords = [str(k).strip() for k in keywords_raw if str(k).strip()]

                    self._skills_cache[skill_name] = {
                        "name": metadata.get("name", skill_name),
                        "description": metadata.get("description", ""),
                        "keywords": keywords,
                        "template": template,
                        "path": str(skill_file),
                        "skill_dir": str(skill_file.parent)
                    }
                except Exception as e:
                    self._skills_cache[skill_name] = {
                        "name": skill_name,
                        "description": f"Skill template (load error: {e})",
                        "keywords": [],
                        "template": f"请帮我完成 {skill_name} 任务。\n\n{{user_extra}}",
                        "path": str(skill_file)
                    }

    def _parse_template(self, content: str) -> tuple[dict, str]:
        """Parse YAML frontmatter and template body."""
        metadata = {}
        template = content

        if content.startswith("---"):
            match = re.match(r"^---\n(.*?)\n---\n(.*)$", content, re.DOTALL)
            if match:
                frontmatter, template = match.groups()
                for line in frontmatter.split("\n"):
                    if ":" in line:
                        key, value = line.split(":", 1)
                        metadata[key.strip()] = value.strip().strip('"\'')

        return metadata, template.strip()

    def is_skill_command(self, message: str) -> bool:
        """Check if message is an explicit /skill command."""
        return message.strip().startswith("/")

    def parse_command(self, message: str) -> tuple[str, str]:
        """
        Parse /skill command into skill name and extra content.

        Returns:
            (skill_name, user_extra)
        """
        message = message.strip()
        if not message.startswith("/"):
            return "", message

        message = message[1:]
        parts = message.split(None, 1)
        skill_name = parts[0] if parts else ""
        user_extra = parts[1] if len(parts) > 1 else ""

        return skill_name, user_extra

    def match_intent(self, message: str) -> Optional[str]:
        """
        Detect implicit skill intent from natural language message.

        Returns skill_name (from frontmatter 'name' field) if a strong match is found, else None.
        This allows the agent to auto-suggest skills without explicit /command.

        Matching rules:
        1. Built-in skills: hardcoded keyword mapping (backward compatibility)
        2. External skills: read from frontmatter 'keywords' field
        """
        msg = message.lower()

        # Built-in skills (hardcoded for stability)
        _builtin_intent_map = [
            (["code review", "代码review", "review一下", "review 一下", "帮我review", "帮我 review",
              "检查代码", "审查代码"], "review"),
            (["解释一下", "解释这段", "讲解一下", "explain", "帮我解释", "这段代码是什么意思",
              "这个函数是什么意思"], "explain"),
            (["生成测试", "写测试", "单元测试", "unit test", "pytest", "测试用例",
              "帮我写测试"], "test"),
            (["重构", "refactor", "优化代码结构", "代码优化建议", "帮我重构"], "refactor"),
            (["深度推理", "思维链", "深入分析", "reason", "深度分析"], "reason"),
        ]

        for keywords, skill_name in _builtin_intent_map:
            if skill_name in self._skills_cache:
                for kw in keywords:
                    if kw in msg:
                        # Return the 'name' field from frontmatter
                        return self._skills_cache[skill_name].get("name", skill_name)

        # External skills: dynamic keyword matching from frontmatter
        # Use word-boundary matching to avoid false positives
        for cache_key, skill_data in self._skills_cache.items():
            keywords = skill_data.get("keywords", [])
            for kw in keywords:
                kw_lower = kw.lower()
                # Require the keyword to appear as a standalone word/phrase,
                # not as a substring of another word
                pattern = r'(?<![a-zA-Z0-9_\u4e00-\u9fff])' + re.escape(kw_lower) + r'(?![a-zA-Z0-9_\u4e00-\u9fff])'
                if re.search(pattern, msg):
                    return skill_data.get("name", cache_key)

        return None

    def expand(
        self,
        skill_name: str,
        user_extra: str = "",
        current_file: Optional[str] = None,
        file_content: Optional[str] = None
    ) -> str:
        """Expand skill template with variables."""
        # Check if skill exists (by cache key or by name field)
        skill = None
        if skill_name in self._skills_cache:
            skill = self._skills_cache[skill_name]
        else:
            # Try to find by name field in frontmatter
            for cache_key, skill_data in self._skills_cache.items():
                if skill_data.get("name") == skill_name:
                    skill = skill_data
                    break

        if skill is None:
            available = ", ".join(f"/{s['name']}" for s in self._skills_cache.values())
            return (
                f"❌ Skill '{skill_name}' 不存在。\n\n"
                f"可用的 skills：{available if available else '(无)'}\n\n"
                f"提示：使用 /skill-name 调用，例如 /review"
            )

        template = skill["template"]
        skill_dir = skill.get("skill_dir", "")

        try:
            expanded = template.format(
                user_extra=user_extra or "",
                current_file=current_file or "(未指定文件)",
                file_content=file_content or "(无文件内容)",
                skill_dir=skill_dir
            )
        except KeyError:
            expanded = template
            expanded = expanded.replace("{user_extra}", user_extra or "")
            expanded = expanded.replace("{current_file}", current_file or "(未指定文件)")
            expanded = expanded.replace("{file_content}", file_content or "(无文件内容)")
            expanded = expanded.replace("{skill_dir}", skill_dir)

        # Prepend skill_dir hint so LLM can resolve relative reference paths
        if skill_dir:
            expanded = f"[Skill目录: {skill_dir}]\n\n" + expanded

        return expanded

    def list_skills(self) -> list[dict]:
        """List all available skills."""
        return [
            {
                "name": skill["name"],
                "description": skill["description"],
                "path": skill["path"]
            }
            for skill in self._skills_cache.values()
        ]

    def skills_summary(self) -> str:
        """Return a compact summary string for system prompt injection."""
        if not self._skills_cache:
            return ""
        lines = []
        for name, skill in self._skills_cache.items():
            desc = skill["description"] or name
            lines.append(f"  /{name} — {desc}")
        return "\n".join(lines)

    def reload(self):
        """Reload all skill templates from disk."""
        self._skills_cache.clear()
        self._load_skills()
