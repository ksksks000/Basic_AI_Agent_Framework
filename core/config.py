import os
from pathlib import Path
from dotenv import load_dotenv


class Config:
    """
    全局配置管理类，从 .env 文件和环境变量加载配置。
    支持优先级：环境变量 > .env 文件 > 默认值
    """

    _instance = None
    _loaded = False

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        if not Config._loaded:
            self._load_env()
            Config._loaded = True

    def _load_env(self):
        env_path = Path(__file__).resolve().parent.parent / ".env"
        load_dotenv(dotenv_path=env_path)

        self.llm_api_key = os.getenv("LLM_API_KEY", "")
        self.llm_base_url = os.getenv("LLM_BASE_URL", "https://api.deepseek.com")
        self.llm_model = os.getenv("LLM_MODEL", "deepseek-chat")
        self.llm_temperature = float(os.getenv("LLM_TEMPERATURE", "0.7"))
        self.llm_max_tokens = int(os.getenv("LLM_MAX_TOKENS", "2048"))

    @property
    def is_configured(self) -> bool:
        return bool(self.llm_api_key and self.llm_api_key != "your_api_key_here")

    def __repr__(self) -> str:
        masked_key = (
            self.llm_api_key[:8] + "..." if len(self.llm_api_key) > 8 else "***"
        )
        return (
            f"Config(api_key={masked_key}, base_url={self.llm_base_url}, "
            f"model={self.llm_model}, temperature={self.llm_temperature}, "
            f"max_tokens={self.llm_max_tokens})"
        )
