"""
工具适配器基类：定义统一的工具适配接口，提供输入/输出格式转换和错误处理与重试机制。
所有具体适配器（MCP、OpenAI 等）均需继承此基类。
"""

import time
import logging
from abc import ABC, abstractmethod
from typing import Any, Callable

from tools.registry import ToolDefinition, ToolRegistry

logger = logging.getLogger(__name__)


class AdapterError(Exception):
    """适配器执行过程中的错误"""

    def __init__(self, message: str, adapter_name: str = "", original_error: Exception | None = None):
        self.adapter_name = adapter_name
        self.original_error = original_error
        super().__init__(f"[{adapter_name}] {message}" if adapter_name else message)


class ToolAdapter(ABC):
    """
    工具适配器基类，提供统一的工具适配接口。

    职责：
    - 统一的工具适配接口（convert_input / convert_output）
    - 输入/输出格式转换
    - 错误处理与重试
    """

    def __init__(
        self,
        registry: ToolRegistry | None = None,
        max_retries: int = 3,
        retry_delay: float = 1.0,
        retry_backoff: float = 2.0,
    ):
        """
        初始化适配器。

        Args:
            registry: 工具注册中心实例，若为 None 则使用全局注册中心
            max_retries: 最大重试次数
            retry_delay: 初始重试延迟（秒）
            retry_backoff: 重试延迟的指数退避因子
        """
        if registry is None:
            from tools.registry import global_registry
            self.registry = global_registry
        else:
            self.registry = registry

        self.max_retries = max_retries
        self.retry_delay = retry_delay
        self.retry_backoff = retry_backoff

    @property
    @abstractmethod
    def adapter_name(self) -> str:
        """适配器名称标识"""
        ...

    @abstractmethod
    def convert_input(self, tool_name: str, external_params: dict) -> dict:
        """
        将外部格式的参数转换为工具内部格式。

        Args:
            tool_name: 工具名称
            external_params: 外部格式的参数字典

        Returns:
            转换后的内部格式参数字典
        """
        ...

    @abstractmethod
    def convert_output(self, tool_name: str, internal_result: str) -> Any:
        """
        将工具内部执行结果转换为外部格式。

        Args:
            tool_name: 工具名称
            internal_result: 工具内部执行结果字符串

        Returns:
            转换后的外部格式结果
        """
        ...

    @abstractmethod
    def get_tool_schema(self, tool_name: str) -> dict:
        """
        获取指定工具的外部格式 Schema 描述。

        Args:
            tool_name: 工具名称

        Returns:
            外部格式的工具 Schema 字典
        """
        ...

    def get_all_tool_schemas(self) -> list[dict]:
        """
        获取所有已注册工具的外部格式 Schema 列表。
        """
        schemas = []
        for tool_name in self.registry.tool_names:
            try:
                schemas.append(self.get_tool_schema(tool_name))
            except AdapterError as e:
                logger.warning(f"获取工具 '{tool_name}' 的 Schema 失败: {e}")
        return schemas

    def execute_with_retry(self, tool_name: str, **kwargs) -> str:
        """
        带重试机制的工具执行。

        采用指数退避策略，在工具执行失败时自动重试。
        重试次数、初始延迟和退避因子可在初始化时配置。

        Args:
            tool_name: 工具名称
            **kwargs: 工具参数

        Returns:
            工具执行结果字符串

        Raises:
            AdapterError: 超过最大重试次数后仍失败时抛出
        """
        last_error: Exception | None = None
        delay = self.retry_delay

        for attempt in range(1, self.max_retries + 1):
            try:
                result = self.registry.execute_tool(tool_name, **kwargs)
                # 检查是否为工具错误结果
                if result.startswith("[Tool Error]"):
                    raise AdapterError(
                        result,
                        adapter_name=self.adapter_name,
                    )
                return result
            except AdapterError:
                raise
            except Exception as e:
                last_error = e
                if attempt < self.max_retries:
                    logger.warning(
                        f"[{self.adapter_name}] 工具 '{tool_name}' 执行失败 "
                        f"(第 {attempt}/{self.max_retries} 次重试)，"
                        f"{delay:.1f}s 后重试: {e}"
                    )
                    time.sleep(delay)
                    delay *= self.retry_backoff
                else:
                    logger.error(
                        f"[{self.adapter_name}] 工具 '{tool_name}' 执行失败，"
                        f"已达到最大重试次数 {self.max_retries}: {e}"
                    )

        raise AdapterError(
            f"工具 '{tool_name}' 执行失败，已重试 {self.max_retries} 次",
            adapter_name=self.adapter_name,
            original_error=last_error,
        )

    def call_tool(self, tool_name: str, external_params: dict) -> Any:
        """
        完整的工具调用流程：参数转换 → 执行（含重试） → 结果转换。

        Args:
            tool_name: 工具名称
            external_params: 外部格式的参数字典

        Returns:
            外部格式的执行结果
        """
        # 1. 参数转换
        try:
            internal_params = self.convert_input(tool_name, external_params)
        except Exception as e:
            raise AdapterError(
                f"参数转换失败: {e}",
                adapter_name=self.adapter_name,
                original_error=e,
            )

        # 2. 执行工具（含重试）
        internal_result = self.execute_with_retry(tool_name, **internal_params)

        # 3. 结果转换
        try:
            return self.convert_output(tool_name, internal_result)
        except Exception as e:
            raise AdapterError(
                f"结果转换失败: {e}",
                adapter_name=self.adapter_name,
                original_error=e,
            )

    def validate_params(self, tool_name: str, params: dict) -> list[str]:
        """
        验证参数是否符合工具定义的 Schema。

        Args:
            tool_name: 工具名称
            params: 待验证的参数字典

        Returns:
            验证错误消息列表，为空表示验证通过
        """
        tool_def = self.registry.get_tool(tool_name)
        if tool_def is None:
            return [f"工具 '{tool_name}' 不存在"]

        errors = []
        schema = tool_def.parameters
        required = schema.get("required", [])
        properties = schema.get("properties", {})

        # 检查必填参数
        for req_param in required:
            if req_param not in params:
                errors.append(f"缺少必填参数: {req_param}")

        # 检查参数类型
        type_map = {"string": str, "integer": int, "number": (int, float), "boolean": bool}
        for key, value in params.items():
            if key in properties:
                expected_type = type_map.get(properties[key]["type"])
                if expected_type and not isinstance(value, expected_type):
                    errors.append(
                        f"参数 '{key}' 类型错误: 期望 {properties[key]['type']}，"
                        f"实际 {type(value).__name__}"
                    )

        return errors
