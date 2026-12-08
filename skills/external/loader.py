"""
外部技能加载器：从 plugins/ 目录加载外部技能。
支持：
  - 从 plugins/ 目录加载外部技能
  - 技能验证与安全检查
  - 技能生命周期管理
  - 与现有 plugins/__init__.py 的 load_plugins 兼容
"""

import importlib.util
import inspect
import sys
from pathlib import Path
from typing import Optional

from skills.skill_manager import SkillManager, SkillDefinition


# plugins/ 目录路径
PLUGINS_DIR = Path(__file__).resolve().parent.parent.parent / "plugins"

# 安全检查：禁止导入的模块列表
BLOCKED_MODULES = {
    "os", "subprocess", "shutil", "ctypes",
    "socket", "http", "urllib",
}

# 安全检查：禁止的函数名模式
BLOCKED_PATTERNS = {
    "exec", "eval", "compile", "__import__",
    "open", "input",
}


class ExternalSkillLoader:
    """
    外部技能加载器。
    从 plugins/ 目录加载外部技能，提供验证、安全检查和生命周期管理。
    与现有 plugins/__init__.py 的 load_plugins 函数兼容。
    """

    def __init__(self, skill_manager: SkillManager = None):
        self.skill_manager = skill_manager or SkillManager()
        self._loaded_plugins: dict[str, dict] = {}  # plugin_name -> metadata

    def validate_plugin(self, py_file: Path) -> tuple[bool, str]:
        """
        验证插件文件的安全性。
        返回 (是否安全, 原因说明)。
        """
        try:
            source = py_file.read_text(encoding="utf-8")
        except Exception as e:
            return False, f"无法读取文件: {e}"

        # 检查是否导入了危险模块
        for mod in BLOCKED_MODULES:
            # 匹配 import os / from os import ...
            patterns = [
                f"import {mod}",
                f"from {mod} import",
                f"from {mod}.",
            ]
            for pattern in patterns:
                if pattern in source:
                    return False, f"检测到受限模块导入: {mod}"

        # 检查是否使用了危险函数
        for pattern in BLOCKED_PATTERNS:
            # 简单检查，避免误报（只检查独立调用）
            if f"{pattern}(" in source and not f"#{pattern}" in source:
                # 排除在字符串中的情况（粗略检查）
                lines = source.split("\n")
                for line in lines:
                    stripped = line.strip()
                    if stripped.startswith("#"):
                        continue
                    if f"{pattern}(" in stripped and not stripped.startswith('"') and not stripped.startswith("'"):
                        return False, f"检测到受限函数调用: {pattern}"

        return True, "安全检查通过"

    def load_plugin(self, py_file: Path, skip_validation: bool = False) -> Optional[list[str]]:
        """
        加载单个插件文件，将其中的 @tool 函数注册为外部技能。
        返回注册的技能名列表，失败返回 None。
        """
        if py_file.name.startswith("_"):
            return None

        # 安全验证
        if not skip_validation:
            is_safe, reason = self.validate_plugin(py_file)
            if not is_safe:
                return None

        module_name = f"plugins.{py_file.stem}"
        registered_skills = []

        try:
            # 如果模块已加载，先卸载
            if module_name in sys.modules:
                del sys.modules[module_name]

            spec = importlib.util.spec_from_file_location(module_name, str(py_file))
            if not spec or not spec.loader:
                return None

            module = importlib.util.module_from_spec(spec)
            sys.modules[module_name] = module
            spec.loader.exec_module(module)

            # 扫描模块中带有 _tool_definition 属性的函数
            for attr_name in dir(module):
                attr = getattr(module, attr_name, None)
                if attr is None or not callable(attr):
                    continue

                tool_def = getattr(attr, "_tool_definition", None)
                if tool_def is not None:
                    skill_name = tool_def.name
                    description = tool_def.description
                    parameters = tool_def.parameters

                    self.skill_manager.register(
                        name=skill_name,
                        func=attr,
                        description=description,
                        category="plugin",
                        source="external",
                        parameters=parameters,
                    )
                    registered_skills.append(skill_name)

            # 记录插件元数据
            self._loaded_plugins[py_file.stem] = {
                "filename": py_file.name,
                "path": str(py_file),
                "skills": registered_skills,
                "loaded": True,
            }

        except Exception:
            return None

        return registered_skills

    def load_all(self, plugins_dir: str = None, skip_validation: bool = False) -> list[str]:
        """
        扫描并加载 plugins/ 目录下所有插件。
        返回成功加载的插件文件名列表。
        """
        scan_dir = Path(plugins_dir) if plugins_dir else PLUGINS_DIR

        if not scan_dir.exists():
            return []

        loaded = []
        for py_file in sorted(scan_dir.glob("*.py")):
            if py_file.name.startswith("_"):
                continue

            result = self.load_plugin(py_file, skip_validation=skip_validation)
            if result is not None:
                loaded.append(py_file.name)

        return loaded

    def unload_plugin(self, plugin_name: str) -> bool:
        """
        卸载指定插件，移除其注册的所有技能。
        """
        metadata = self._loaded_plugins.get(plugin_name)
        if metadata is None:
            return False

        # 移除该插件注册的所有技能
        for skill_name in metadata.get("skills", []):
            self.skill_manager.unregister(skill_name)

        # 从 sys.modules 中移除
        module_name = f"plugins.{plugin_name}"
        if module_name in sys.modules:
            del sys.modules[module_name]

        del self._loaded_plugins[plugin_name]
        return True

    def reload_plugin(self, plugin_name: str, plugins_dir: str = None) -> Optional[list[str]]:
        """重新加载指定插件"""
        self.unload_plugin(plugin_name)

        scan_dir = Path(plugins_dir) if plugins_dir else PLUGINS_DIR
        py_file = scan_dir / f"{plugin_name}.py"

        if not py_file.exists():
            return None

        return self.load_plugin(py_file)

    def list_loaded_plugins(self) -> list[dict]:
        """列出所有已加载的外部插件"""
        return list(self._loaded_plugins.values())

    def get_plugin_info(self, plugin_name: str) -> Optional[dict]:
        """获取指定插件的详细信息"""
        return self._loaded_plugins.get(plugin_name)

    @property
    def loaded_plugin_count(self) -> int:
        return len(self._loaded_plugins)

    def __repr__(self):
        return f"ExternalSkillLoader(plugins={self.loaded_plugin_count})"


def load_external_skills(skill_manager: SkillManager = None, plugins_dir: str = None) -> list[str]:
    """
    便捷函数：扫描并加载所有外部技能到指定的 SkillManager。
    与现有 plugins/__init__.py 的 load_plugins 函数兼容。
    返回成功加载的插件文件名列表。
    """
    loader = ExternalSkillLoader(skill_manager)
    return loader.load_all(plugins_dir)
