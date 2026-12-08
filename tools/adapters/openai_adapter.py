"""
OpenAI Function Calling 工具适配器：实现 OpenAI Function Calling 格式的工具适配，
包括 Schema 转换和结果格式化。
"""

import json
import logging
from typing import Any

from tools.adapters.base_adapter import ToolAdapter, AdapterError
from tools.registry import ToolDefinition

logger = logging.getLogger(__name__)


class OpenAIAdapter(ToolAdapter):
    """
    OpenAI Function Calling 工具适配器。

    将内部工具注册中心中的工具适配为 OpenAI Function Calling 格式，
    支持 Schema 转换、参数解析和结果格式化。

    OpenAI Function Calling 工具格式：
    {
        "type": "function",
        "function": {
            "name": "tool_name",
            "description": "工具描述",
            "parameters": {
                "type": "object",
                "properties": {...},
                "required": [...]
            }
        }
    }

    OpenAI 工具调用消息格式：
    {
        "role": "assistant",
        "content": null,
        "tool_calls": [
            {
                "id": "call_xxx",
                "type": "function",
                "function": {
                    "name": "tool_name",
                    "arguments": "{\\"param1\\": \\"value1\\"}"
                }
            }
        ]
    }

    OpenAI 工具结果消息格式：
    {
        "role": "tool",
        "tool_call_id": "call_xxx",
        "content": "结果文本"
    }
    """

    @property
    def adapter_name(self) -> str:
        return "OpenAI"

    def convert_input(self, tool_name: str, external_params: dict) -> dict:
        """
        将 OpenAI Function Calling 格式的参数转换为内部工具格式。

        OpenAI 的 arguments 是 JSON 字符串，需解析为字典。

        Args:
            tool_name: 工具名称
            external_params: OpenAI 格式的参数，可能包含:
                - "arguments": JSON 字符串或字典
                - "tool_call_id": 工具调用 ID（可选）

        Returns:
            内部工具格式的参数字典
        """
        arguments = external_params.get("arguments", external_params)

        # OpenAI 的 arguments 是 JSON 字符串，需解析
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments)
            except json.JSONDecodeError as e:
                raise AdapterError(
                    f"OpenAI arguments JSON 解析失败: {e}",
                    adapter_name=self.adapter_name,
                )

        if not isinstance(arguments, dict):
            raise AdapterError(
                f"OpenAI 参数格式错误: arguments 应为字典，实际为 {type(arguments).__name__}",
                adapter_name=self.adapter_name,
            )

        # 参数验证
        errors = self.validate_params(tool_name, arguments)
        if errors:
            raise AdapterError(
                f"OpenAI 参数验证失败: {'; '.join(errors)}",
                adapter_name=self.adapter_name,
            )

        return arguments

    def convert_output(self, tool_name: str, internal_result: str) -> dict:
        """
        将内部工具执行结果转换为 OpenAI 工具结果消息格式。

        Args:
            tool_name: 工具名称
            internal_result: 工具执行结果字符串

        Returns:
            OpenAI 格式的工具结果消息字典
        """
        return {
            "role": "tool",
            "name": tool_name,
            "content": internal_result,
        }

    def get_tool_schema(self, tool_name: str) -> dict:
        """
        获取指定工具的 OpenAI Function Calling 格式 Schema。

        直接使用 ToolDefinition 的 to_openai_format() 方法。

        Args:
            tool_name: 工具名称

        Returns:
            OpenAI Function Calling 格式的工具描述字典
        """
        tool_def = self.registry.get_tool(tool_name)
        if tool_def is None:
            raise AdapterError(
                f"工具 '{tool_name}' 不存在",
                adapter_name=self.adapter_name,
            )

        return tool_def.to_openai_format()

    def get_tools_for_chat(self) -> list[dict]:
        """
        获取所有工具的 OpenAI Function Calling 格式列表，
        可直接传入 chat.completions.create 的 tools 参数。

        Returns:
            OpenAI 格式的工具列表
        """
        return self.get_all_tool_schemas()

    def handle_tool_call(self, tool_call: dict) -> dict:
        """
        处理 OpenAI 返回的单个 tool_call 对象。

        解析 tool_call 中的 function.name 和 function.arguments，
        执行对应工具并返回 OpenAI 格式的结果消息。

        Args:
            tool_call: OpenAI 返回的 tool_call 对象，格式：
                {
                    "id": "call_xxx",
                    "type": "function",
                    "function": {
                        "name": "tool_name",
                        "arguments": "{...}"
                    }
                }

        Returns:
            OpenAI 格式的工具结果消息，包含 tool_call_id
        """
        call_id = tool_call.get("id", "")
        function_info = tool_call.get("function", {})
        tool_name = function_info.get("name", "")
        arguments = function_info.get("arguments", "{}")

        try:
            result = self.call_tool(tool_name, {"arguments": arguments})
            # 补充 tool_call_id
            result["tool_call_id"] = call_id
            return result
        except AdapterError as e:
            return {
                "role": "tool",
                "tool_call_id": call_id,
                "name": tool_name,
                "content": f"[Tool Error] {e}",
            }

    def handle_tool_calls(self, tool_calls: list[dict]) -> list[dict]:
        """
        批量处理 OpenAI 返回的 tool_calls 列表。

        Args:
            tool_calls: OpenAI 返回的 tool_calls 列表

        Returns:
            OpenAI 格式的工具结果消息列表
        """
        results = []
        for tool_call in tool_calls:
            result = self.handle_tool_call(tool_call)
            results.append(result)
        return results

    def build_enhanced_schema(self, tool_name: str, examples: list[dict] | None = None) -> dict:
        """
        构建增强版的 OpenAI 工具 Schema，可包含示例和更详细的描述。

        Args:
            tool_name: 工具名称
            examples: 参数示例列表，格式: [{"param1": "value1"}]

        Returns:
            增强版的 OpenAI 工具 Schema
        """
        tool_def = self.registry.get_tool(tool_name)
        if tool_def is None:
            raise AdapterError(
                f"工具 '{tool_name}' 不存在",
                adapter_name=self.adapter_name,
            )

        schema = tool_def.to_openai_format()

        # 在 description 中追加示例信息
        if examples:
            example_str = json.dumps(examples[0], ensure_ascii=False, indent=2)
            schema["function"]["description"] += f"\n\n示例参数: {example_str}"

        return schema

    def parse_streaming_tool_call(self, delta: dict, accumulated: dict | None = None) -> dict:
        """
        解析流式响应中的工具调用增量（delta）。

        OpenAI 流式响应中，tool_calls 的内容是逐步返回的，
        需要累积拼接 function.arguments 片段。

        Args:
            delta: 流式响应中的 tool_calls delta
            accumulated: 之前累积的 tool_call 信息

        Returns:
            更新后的累积 tool_call 信息
        """
        if accumulated is None:
            accumulated = {
                "id": delta.get("id", ""),
                "type": "function",
                "function": {"name": "", "arguments": ""},
            }

        # 更新 ID（通常在第一个 delta 中出现）
        if delta.get("id"):
            accumulated["id"] = delta["id"]

        # 更新 function 信息
        func_delta = delta.get("function", {})
        if func_delta.get("name"):
            accumulated["function"]["name"] += func_delta["name"]
        if func_delta.get("arguments"):
            accumulated["function"]["arguments"] += func_delta["arguments"]

        return accumulated
