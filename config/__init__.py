"""
配置管理模块：从 .env 和 config/ 目录加载配置。
"""

from config.settings import load_config

__all__ = ["load_config"]
