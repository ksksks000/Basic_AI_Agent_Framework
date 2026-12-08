"""
内置技能模块：从 tools/builtins/ 自动注册技能。
"""

from skills.builtin.skill_registry import load_builtin_skills, BuiltinSkillRegistry

__all__ = ["load_builtin_skills", "BuiltinSkillRegistry"]
