"""
外部技能模块：从 plugins/ 目录加载外部技能。
"""

from skills.external.loader import load_external_skills, ExternalSkillLoader

__all__ = ["load_external_skills", "ExternalSkillLoader"]
