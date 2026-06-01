"""
工具注册中心：支持装饰器注册、自动生成 JSON Schema、统一调用接口。
设计原则：开闭原则 — 新增工具只需用 @tool 装饰器标注，无需修改注册中心代码。
"""

import inspect
import json
from typing import Callable, Any


class ToolDefinition:
    """
    单个工具的定义，包含函数引用、名称、描述、参数 Schema。
    """

    def __init__(self, func: Callable, name: str, description: str):
        self.func = func
        self.name = name
        self.description = description
        self.parameters = self._build_parameters_schema()

    def _build_parameters_schema(self) -> dict:
        """
        从函数签名自动生成 JSON Schema 格式的参数描述。
        支持 str, int, float, bool 基本类型的自动推断。
        """
        sig = inspect.signature(self.func)
        properties = {}
        required = []

        type_map = {
            str: "string",
            int: "integer",
            float: "number",
            bool: "boolean",
        }

        for param_name, param in sig.parameters.items():
            if param_name == "self":
                continue

            param_type = param.annotation if param.annotation != inspect.Parameter.empty else str
            json_type = type_map.get(param_type, "string")

            prop = {"type": json_type}

            if param.default != inspect.Parameter.empty:
                prop["default"] = param.default
            else:
                required.append(param_name)

            properties[param_name] = prop

        schema = {
            "type": "object",
            "properties": properties,
        }
        if required:
            schema["required"] = required

        return schema

    def to_openai_format(self) -> dict:
        """
        生成 OpenAI Function Calling 格式的工具描述。
        此格式可直接传入 chat.completions.create 的 tools 参数。
        """
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }

    def execute(self, **kwargs) -> str:
        """
        执行工具函数，将结果转为字符串返回。
        所有异常被捕获，确保不会因工具执行错误导致 Agent 崩溃。
        """
        try:
            result = self.func(**kwargs)
            return str(result)
        except Exception as e:
            return f"[Tool Error] {self.name} 执行失败: {e}"

    def __repr__(self) -> str:
        return f"ToolDefinition(name={self.name}, params={list(self.parameters.get('properties', {}).keys())})"


class ToolRegistry:
    """
    工具注册中心，管理所有可用工具。
    支持装饰器注册和手动注册两种方式。
    """

    def __init__(self):
        self._tools: dict[str, ToolDefinition] = {}

    def register(self, name: str = None, description: str = None):
        """
        装饰器方式注册工具。

        用法：
            @registry.register(description="获取当前时间")
            def get_current_time() -> str:
                ...

            @registry.register(name="calc", description="计算器")
            def calculator(expression: str) -> str:
                ...
        """
        def decorator(func: Callable) -> Callable:
            tool_name = name or func.__name__
            tool_desc = description or func.__doc__ or "No description"
            tool_def = ToolDefinition(func, tool_name, tool_desc.strip())
            self._tools[tool_name] = tool_def
            func._tool_definition = tool_def
            return func

        return decorator

    def register_function(self, func: Callable, name: str = None, description: str = None):
        """
        手动注册工具函数（非装饰器方式）。
        """
        tool_name = name or func.__name__
        tool_desc = description or func.__doc__ or "No description"
        tool_def = ToolDefinition(func, tool_name, tool_desc.strip())
        self._tools[tool_name] = tool_def
        return tool_def

    def get_tool(self, name: str) -> ToolDefinition | None:
        return self._tools.get(name)

    def execute_tool(self, name: str, **kwargs) -> str:
        """
        按名称执行工具，若工具不存在返回错误提示。
        """
        tool = self._tools.get(name)
        if tool is None:
            return f"[Tool Error] 工具 '{name}' 不存在。可用工具: {list(self._tools.keys())}"
        return tool.execute(**kwargs)

    def get_all_tools_schema(self) -> list[dict]:
        """
        获取所有工具的 OpenAI Function Calling 格式 Schema 列表。
        """
        return [tool.to_openai_format() for tool in self._tools.values()]

    def get_tools_description(self) -> str:
        """
        生成工具列表的文本描述，用于 ReAct Prompt 中告知 Agent 可用工具。
        """
        lines = []
        for tool in self._tools.values():
            params = tool.parameters.get("properties", {})
            param_str = ", ".join(
                f"{k}: {v['type']}" for k, v in params.items()
            )
            lines.append(f"- {tool.name}({param_str}): {tool.description}")
        return "\n".join(lines)

    @property
    def tool_names(self) -> list[str]:
        return list(self._tools.keys())

    @property
    def tool_count(self) -> int:
        return len(self._tools)

    def __repr__(self) -> str:
        return f"ToolRegistry(tools={self.tool_names})"


global_registry = ToolRegistry()


def tool(name: str = None, description: str = None):
    """
    全局快捷装饰器，使用全局注册中心注册工具。

    用法：
        @tool(description="获取当前时间")
        def get_current_time() -> str:
            ...
    """
    return global_registry.register(name=name, description=description)
