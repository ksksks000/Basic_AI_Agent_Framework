"""
技能管理模块：提供技能注册、发现、加载与管理能力。
"""

from skills.builtin import load_builtin_skills
from skills.external import load_external_skills
from skills.skill_manager import SkillManager

__all__ = ["SkillManager", "load_builtin_skills", "load_external_skills"]
