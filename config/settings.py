"""
配置加载器：从 .env 文件和 config/ 目录加载配置。
支持：
  - .env 文件加载（优先级最高）
  - config/ 目录下的 JSON/YAML 配置文件
  - 环境变量覆盖
  - 配置验证与默认值
"""

import json
import os
from pathlib import Path
from typing import Any, Optional


# 项目根目录
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# 配置目录
CONFIG_DIR = PROJECT_ROOT / "config"

# 默认配置值
DEFAULT_CONFIG = {
    "llm_api_key": "",
    "llm_base_url": "https://api.deepseek.com",
    "llm_model": "deepseek-chat",
    "llm_temperature": 0.7,
    "llm_max_tokens": 2048,
    "web_host": "0.0.0.0",
    "web_port": 7860,
    "log_level": "INFO",
    "log_dir": "logs",
    "data_dir": "data",
    "plugins_dir": "plugins",
}


def _load_dotenv(env_path: Path = None) -> dict:
    """
    加载 .env 文件中的配置。
    使用 python-dotenv（如果可用），否则手动解析。
    """
    if env_path is None:
        env_path = PROJECT_ROOT / ".env"

    config = {}

    if not env_path.exists():
        return config

    try:
        from dotenv import dotenv_values
        values = dotenv_values(str(env_path))
        config.update({k.lower(): v for k, v in values.items() if v is not None})
    except ImportError:
        # 手动解析 .env 文件
        with open(env_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                if "=" in line:
                    key, _, value = line.partition("=")
                    key = key.strip().lower()
                    value = value.strip().strip('"').strip("'")
                    if value:
                        config[key] = value

    return config


def _load_config_dir(config_dir: Path = None) -> dict:
    """
    从 config/ 目录加载 JSON 配置文件。
    支持的文件格式：.json
    """
    if config_dir is None:
        config_dir = CONFIG_DIR

    config = {}

    if not config_dir.exists():
        return config

    for json_file in sorted(config_dir.glob("*.json")):
        try:
            with open(json_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    config.update(data)
        except (json.JSONDecodeError, IOError):
            pass

    return config


def _load_env_vars() -> dict:
    """
    从环境变量加载配置。
    只加载以 LLM_ / WEB_ / LOG_ / APP_ 开头的环境变量。
    """
    config = {}
    prefixes = ("LLM_", "WEB_", "LOG_", "APP_")

    for key, value in os.environ.items():
        for prefix in prefixes:
            if key.startswith(prefix):
                config_key = key.lower()
                config[config_key] = value
                break

    return config


def _convert_types(config: dict) -> dict:
    """
    将配置值转换为正确的类型。
    """
    type_map = {
        "llm_temperature": float,
        "llm_max_tokens": int,
        "web_port": int,
    }

    for key, type_fn in type_map.items():
        if key in config:
            try:
                config[key] = type_fn(config[key])
            except (ValueError, TypeError):
                config[key] = DEFAULT_CONFIG.get(key)

    return config


def load_config(
    env_path: str = None,
    config_dir: str = None,
    use_env_vars: bool = True,
) -> dict:
    """
    加载配置，优先级从高到低：
      1. 环境变量（如果 use_env_vars=True）
      2. .env 文件
      3. config/ 目录下的 JSON 文件
      4. 默认值

    Args:
        env_path: .env 文件路径，默认为项目根目录下的 .env
        config_dir: 配置目录路径，默认为项目根目录下的 config/
        use_env_vars: 是否从环境变量加载配置

    Returns:
        合并后的配置字典
    """
    # 从默认值开始
    config = dict(DEFAULT_CONFIG)

    # 加载 config/ 目录下的 JSON 文件（最低优先级）
    dir_config = _load_config_dir(Path(config_dir) if config_dir else None)
    config.update(dir_config)

    # 加载 .env 文件
    env_config = _load_dotenv(Path(env_path) if env_path else None)
    config.update(env_config)

    # 加载环境变量（最高优先级）
    if use_env_vars:
        env_vars = _load_env_vars()
        config.update(env_vars)

    # 类型转换
    config = _convert_types(config)

    return config


def get_config_value(key: str, default: Any = None) -> Any:
    """
    获取单个配置值。
    按优先级从环境变量、.env 文件、默认值中查找。
    """
    # 先检查环境变量
    env_key = key.upper()
    for prefix in ("LLM_", "WEB_", "LOG_", "APP_"):
        prefixed = f"{prefix}{env_key}"
        if prefixed in os.environ:
            return os.environ[prefixed]

    # 加载完整配置
    config = load_config()
    return config.get(key, default)
