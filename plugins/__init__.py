"""
插件动态加载系统。
自动扫描 plugins/ 目录下的 Python 文件，将使用 @tool 装饰器的函数注册为技能。
插件开发指南：
  1. 在 plugins/ 目录下创建 .py 文件
  2. 使用 @tool 装饰器定义工具函数
  3. 重启程序或调用 /plugins reload 即可自动加载
"""

import importlib.util
import sys
from pathlib import Path

from tools.registry import global_registry
from utils.logger import get_trace_logger

PLUGINS_DIR = Path(__file__).resolve().parent


def load_plugins(plugins_dir: str = None, registry=None) -> list[str]:
    """
    扫描并加载插件目录下所有 Python 文件中的 @tool 装饰器函数。

    Args:
        plugins_dir: 插件目录路径，默认为项目 plugins/ 目录
        registry: ToolRegistry 实例，默认使用 global_registry

    Returns:
        成功加载的插件文件名列表
    """
    if plugins_dir is None:
        plugins_dir = str(PLUGINS_DIR)
    if registry is None:
        registry = global_registry

    logger = get_trace_logger()
    plugins_path = Path(plugins_dir)

    if not plugins_path.exists():
        logger.system_event(f"Plugins directory not found: {plugins_dir}")
        return []

    loaded = []
    before_tools = set(registry.tool_names)

    for py_file in sorted(plugins_path.glob("*.py")):
        if py_file.name.startswith("_"):
            continue

        module_name = f"plugins.{py_file.stem}"

        try:
            if module_name in sys.modules:
                del sys.modules[module_name]

            spec = importlib.util.spec_from_file_location(module_name, str(py_file))
            if spec and spec.loader:
                module = importlib.util.module_from_spec(spec)
                sys.modules[module_name] = module
                spec.loader.exec_module(module)

                loaded.append(py_file.name)
                logger.plugin_loaded(
                    plugin_name=py_file.stem, plugin_path=str(py_file)
                )
        except Exception as e:
            logger.plugin_error(plugin_name=py_file.stem, error=str(e))

    after_tools = set(registry.tool_names)
    new_tools = after_tools - before_tools

    if new_tools:
        logger.system_event(
            f"Plugins loaded: {len(loaded)} files, {len(new_tools)} new tools: {list(new_tools)}"
        )

    return loaded


def list_plugins(plugins_dir: str = None) -> list[dict]:
    """
    列出插件目录下所有可用的插件文件。

    Returns:
        插件信息列表 [{"filename": str, "path": str, "loaded": bool}]
    """
    if plugins_dir is None:
        plugins_dir = str(PLUGINS_DIR)

    plugins_path = Path(plugins_dir)
    if not plugins_path.exists():
        return []

    result = []
    for py_file in sorted(plugins_path.glob("*.py")):
        if py_file.name.startswith("_"):
            continue
        result.append({
            "filename": py_file.name,
            "path": str(py_file),
        })

    return result
