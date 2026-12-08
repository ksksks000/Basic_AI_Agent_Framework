"""
技能管理器：统一管理内置技能和外部技能的注册、发现、执行与生命周期。
"""

import time
from typing import Any, Callable, Optional


class SkillDefinition:
    """
    单个技能的定义，包含元数据和执行函数。
    """

    def __init__(
        self,
        name: str,
        func: Callable,
        description: str = "",
        category: str = "general",
        source: str = "unknown",
        parameters: dict = None,
    ):
        self.name = name
        self.func = func
        self.description = description or (func.__doc__ or "").strip()
        self.category = category
        self.source = source  # builtin / external
        self.parameters = parameters or {}
        self.created_at = time.time()
        self.call_count = 0
        self.last_error: Optional[str] = None

    def execute(self, **kwargs) -> str:
        """执行技能函数"""
        try:
            result = self.func(**kwargs)
            self.call_count += 1
            return str(result)
        except Exception as e:
            self.last_error = str(e)
            raise

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "category": self.category,
            "source": self.source,
            "parameters": self.parameters,
            "call_count": self.call_count,
            "last_error": self.last_error,
        }

    def __repr__(self):
        return f"SkillDefinition(name={self.name}, source={self.source}, category={self.category})"


class SkillManager:
    """
    技能管理器：统一管理内置技能和外部技能。
    提供技能注册、发现、执行、统计等功能。
    """

    def __init__(self):
        self._skills: dict[str, SkillDefinition] = {}

    def register(
        self,
        name: str,
        func: Callable,
        description: str = "",
        category: str = "general",
        source: str = "unknown",
        parameters: dict = None,
    ) -> SkillDefinition:
        """注册一个技能"""
        skill = SkillDefinition(
            name=name,
            func=func,
            description=description,
            category=category,
            source=source,
            parameters=parameters,
        )
        self._skills[name] = skill
        return skill

    def unregister(self, name: str) -> bool:
        """注销一个技能"""
        if name in self._skills:
            del self._skills[name]
            return True
        return False

    def get(self, name: str) -> Optional[SkillDefinition]:
        """获取指定技能"""
        return self._skills.get(name)

    def execute(self, name: str, **kwargs) -> str:
        """执行指定技能"""
        skill = self._skills.get(name)
        if skill is None:
            return f"[Skill Error] 技能 '{name}' 不存在。可用技能: {list(self._skills.keys())}"
        return skill.execute(**kwargs)

    def discover(self, category: str = None, source: str = None) -> list[SkillDefinition]:
        """发现技能（按类别或来源过滤）"""
        results = list(self._skills.values())
        if category:
            results = [s for s in results if s.category == category]
        if source:
            results = [s for s in results if s.source == source]
        return results

    def list_skills(self) -> list[dict]:
        """列出所有技能的元数据"""
        return [s.to_dict() for s in self._skills.values()]

    @property
    def skill_names(self) -> list[str]:
        return list(self._skills.keys())

    @property
    def skill_count(self) -> int:
        return len(self._skills)

    def __repr__(self):
        return f"SkillManager(skills={self.skill_count})"
