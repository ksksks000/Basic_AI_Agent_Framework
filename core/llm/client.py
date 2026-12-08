from openai import OpenAI
from core.config import Config


class LLMClient:
    """
    LLM API 调用封装，兼容 OpenAI 和 DeepSeek 等兼容 API。
    基于 OpenAI SDK，通过切换 base_url 实现多后端支持。
    """

    def __init__(self, config: Config = None):
        self.config = config or Config()
        if not self.config.is_configured:
            raise ValueError(
                "LLM API Key 未配置！请在 .env 文件中设置 LLM_API_KEY，"
                "或通过环境变量传入。参考 .env.example 文件。"
            )
        self.client = OpenAI(
            api_key=self.config.llm_api_key,
            base_url=self.config.llm_base_url,
        )

    def chat(
        self,
        messages: list[dict],
        temperature: float = None,
        max_tokens: int = None,
        stream: bool = False,
    ) -> str:
        """
        调用 LLM 进行对话。

        Args:
            messages: 消息列表，格式为 [{"role": "user", "content": "..."}]
            temperature: 生成温度，None 则使用配置默认值
            max_tokens: 最大生成 token 数，None 则使用配置默认值
            stream: 是否使用流式输出

        Returns:
            模型生成的文本回复
        """
        temperature = temperature if temperature is not None else self.config.llm_temperature
        max_tokens = max_tokens if max_tokens is not None else self.config.llm_max_tokens

        if stream:
            return self._chat_stream(messages, temperature, max_tokens)

        response = self.client.chat.completions.create(
            model=self.config.llm_model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        return response.choices[0].message.content

    def _chat_stream(
        self,
        messages: list[dict],
        temperature: float,
        max_tokens: int,
    ):
        """
        流式调用 LLM，逐 token 输出。
        使用 Python 生成器实现，调用方可逐步获取内容。
        """
        stream = self.client.chat.completions.create(
            model=self.config.llm_model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            stream=True,
        )
        collected_content = []
        for chunk in stream:
            if chunk.choices and chunk.choices[0].delta.content:
                content = chunk.choices[0].delta.content
                collected_content.append(content)
                yield content
        return "".join(collected_content)

    def chat_with_usage(
        self,
        messages: list[dict],
        temperature: float = None,
        max_tokens: int = None,
    ) -> dict:
        """
        调用 LLM 并返回回复及 token 使用量。

        Returns:
            {"content": str, "usage": {"prompt_tokens": int, "completion_tokens": int, "total_tokens": int}}
        """
        temperature = temperature if temperature is not None else self.config.llm_temperature
        max_tokens = max_tokens if max_tokens is not None else self.config.llm_max_tokens

        response = self.client.chat.completions.create(
            model=self.config.llm_model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        usage = response.usage
        return {
            "content": response.choices[0].message.content,
            "usage": {
                "prompt_tokens": usage.prompt_tokens,
                "completion_tokens": usage.completion_tokens,
                "total_tokens": usage.total_tokens,
            },
        }
