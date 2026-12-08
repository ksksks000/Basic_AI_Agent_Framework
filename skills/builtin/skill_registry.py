"""
内置技能注册器：从 tools/builtins/ 自动发现并注册技能。
支持：
  - 从 tools/builtins/ 自动注册技能
  - 技能元数据管理（名称、描述、参数）
  - 技能发现
"""

import importlib
import inspect
import sys
from pathlib import Path
from typing import Optional

from skills.skill_manager import SkillManager, SkillDefinition


# tools/builtins/ 目录路径
BUILTINS_DIR = Path(__file__).resolve().parent.parent.parent / "tools" / "builtins"


class BuiltinSkillRegistry:
    """
    内置技能注册器。
    扫描 tools/builtins/ 目录下的 Python 模块，将其中使用 @tool 装饰器的函数注册为内置技能。
    """

    def __init__(self, skill_manager: SkillManager = None):
        self.skill_manager = skill_manager or SkillManager()
        self._registered_modules: list[str] = []

    def scan_and_register(self, builtins_dir: str = None) -> list[str]:
        """
        扫描 tools/builtins/ 目录，自动注册所有内置技能。
        返回成功注册的模块名列表。
        """
        scan_dir = Path(builtins_dir) if builtins_dir else BUILTINS_DIR

        if not scan_dir.exists():
            return []

        registered = []

        for py_file in sorted(scan_dir.glob("*.py")):
            if py_file.name.startswith("_"):
                continue

            module_name = f"tools.builtins.{py_file.stem}"

            try:
                # 导入模块（如果尚未导入）
                if module_name not in sys.modules:
                    module = importlib.import_module(module_name)
                else:
                    module = sys.modules[module_name]

                # 扫描模块中带有 _tool_definition 属性的函数
                for attr_name in dir(module):
                    attr = getattr(module, attr_name, None)
                    if attr is None or not callable(attr):
                        continue

                    tool_def = getattr(attr, "_tool_definition", None)
                    if tool_def is not None:
                        # 从 ToolDefinition 提取元数据
                        skill_name = tool_def.name
                        description = tool_def.description
                        parameters = tool_def.parameters

                        self.skill_manager.register(
                            name=skill_name,
                            func=attr,
                            description=description,
                            category="builtin",
                            source="builtin",
                            parameters=parameters,
                        )

                self._registered_modules.append(module_name)
                registered.append(py_file.stem)

            except Exception as e:
                # 注册失败不中断其他模块
                pass

        return registered

    def get_skill_info(self, name: str) -> Optional[dict]:
        """获取指定内置技能的详细信息"""
        skill = self.skill_manager.get(name)
        if skill and skill.source == "builtin":
            return skill.to_dict()
        return None

    def list_builtin_skills(self) -> list[dict]:
        """列出所有已注册的内置技能"""
        return [
            s.to_dict() for s in self.skill_manager.discover(source="builtin")
        ]

    @property
    def registered_modules(self) -> list[str]:
        return list(self._registered_modules)

    def __repr__(self):
        return f"BuiltinSkillRegistry(modules={len(self._registered_modules)}, skills={len(self.list_builtin_skills())})"


def load_builtin_skills(skill_manager: SkillManager = None, builtins_dir: str = None) -> list[str]:
    """
    便捷函数：扫描并注册所有内置技能到指定的 SkillManager。
    如果未提供 skill_manager，创建一个新的实例。
    返回成功注册的模块名列表。
    """
    registry = BuiltinSkillRegistry(skill_manager)
    return registry.scan_and_register(builtins_dir)
