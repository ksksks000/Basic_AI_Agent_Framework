"""
MCP 协议工具适配器：实现 MCP（Model Context Protocol）协议的工具适配，
包括工具发现与注册、参数格式转换。
"""

import json
import logging
from typing import Any

from tools.adapters.base_adapter import ToolAdapter, AdapterError
from tools.registry import ToolDefinition

logger = logging.getLogger(__name__)


class MCPAdapter(ToolAdapter):
    """
    MCP 协议工具适配器。

    将内部工具注册中心中的工具适配为 MCP 协议格式，
    支持工具发现、参数格式转换和结果格式化。

    MCP 协议工具描述格式：
    {
        "name": "tool_name",
        "description": "工具描述",
        "inputSchema": {
            "type": "object",
            "properties": {...},
            "required": [...]
        }
    }

    MCP 调用请求格式：
    {
        "name": "tool_name",
        "arguments": {
            "param1": "value1",
            ...
        }
    }

    MCP 调用响应格式：
    {
        "content": [
            {
                "type": "text",
                "text": "结果文本"
            }
        ],
        "isError": false
    }
    """

    @property
    def adapter_name(self) -> str:
        return "MCP"

    def convert_input(self, tool_name: str, external_params: dict) -> dict:
        """
        将 MCP 协议格式的参数转换为内部工具格式。

        MCP 协议中参数以 arguments 字段传递，需提取并转换。

        Args:
            tool_name: 工具名称
            external_params: MCP 格式的参数，通常包含 "arguments" 键

        Returns:
            内部工具格式的参数字典
        """
        # MCP 请求中参数在 arguments 字段中
        arguments = external_params.get("arguments", external_params)

        if not isinstance(arguments, dict):
            raise AdapterError(
                f"MCP 参数格式错误: arguments 应为字典，实际为 {type(arguments).__name__}",
                adapter_name=self.adapter_name,
            )

        # 参数验证
        errors = self.validate_params(tool_name, arguments)
        if errors:
            raise AdapterError(
                f"MCP 参数验证失败: {'; '.join(errors)}",
                adapter_name=self.adapter_name,
            )

        # MCP 协议中整数参数可能以字符串形式传递，需类型转换
        converted = {}
        tool_def = self.registry.get_tool(tool_name)
        if tool_def:
            properties = tool_def.parameters.get("properties", {})
            for key, value in arguments.items():
                if key in properties:
                    prop_type = properties[key].get("type", "string")
                    converted[key] = self._convert_type(value, prop_type)
                else:
                    converted[key] = value
        else:
            converted = dict(arguments)

        return converted

    def convert_output(self, tool_name: str, internal_result: str) -> dict:
        """
        将内部工具执行结果转换为 MCP 协议响应格式。

        Args:
            tool_name: 工具名称
            internal_result: 工具执行结果字符串

        Returns:
            MCP 格式的响应字典
        """
        is_error = internal_result.startswith("[Tool Error]") or internal_result.startswith("[Error]")

        return {
            "content": [
                {
                    "type": "text",
                    "text": internal_result,
                }
            ],
            "isError": is_error,
        }

    def get_tool_schema(self, tool_name: str) -> dict:
        """
        获取指定工具的 MCP 协议格式 Schema。

        MCP 使用 inputSchema 而非 parameters 来描述参数。

        Args:
            tool_name: 工具名称

        Returns:
            MCP 格式的工具描述字典
        """
        tool_def = self.registry.get_tool(tool_name)
        if tool_def is None:
            raise AdapterError(
                f"工具 '{tool_name}' 不存在",
                adapter_name=self.adapter_name,
            )

        return {
            "name": tool_def.name,
            "description": tool_def.description,
            "inputSchema": tool_def.parameters,
        }

    def discover_tools(self) -> list[dict]:
        """
        发现所有已注册工具，返回 MCP 格式的工具列表。

        Returns:
            MCP 格式的工具描述列表
        """
        return self.get_all_tool_schemas()

    def register_external_tool(self, mcp_tool: dict) -> ToolDefinition | None:
        """
        将 MCP 协议格式的外部工具注册到内部注册中心。

        Args:
            mcp_tool: MCP 格式的工具描述，包含 name, description, inputSchema

        Returns:
            注册成功返回 ToolDefinition，失败返回 None
        """
        name = mcp_tool.get("name")
        description = mcp_tool.get("description", "")
        input_schema = mcp_tool.get("inputSchema", {})

        if not name:
            logger.warning("MCP 工具缺少 name 字段，跳过注册")
            return None

        # 创建一个适配函数，用于包装外部 MCP 工具
        def external_tool_executor(**kwargs):
            """外部 MCP 工具的执行代理"""
            return f"[MCP External] 工具 '{name}' 需通过 MCP 客户端调用，参数: {json.dumps(kwargs, ensure_ascii=False)}"

        external_tool_executor.__name__ = name
        external_tool_executor.__doc__ = description

        tool_def = self.registry.register_function(
            external_tool_executor,
            name=name,
            description=description,
        )

        # 覆盖自动生成的参数 Schema 为 MCP 提供的 Schema
        if input_schema:
            tool_def.parameters = input_schema

        logger.info(f"[MCP] 已注册外部工具: {name}")
        return tool_def

    def handle_request(self, request: dict) -> dict:
        """
        处理 MCP 协议的工具调用请求。

        Args:
            request: MCP 格式的调用请求，包含 name 和 arguments

        Returns:
            MCP 格式的响应
        """
        method = request.get("method", "")
        req_id = request.get("id")

        # 工具列表请求
        if method == "tools/list":
            return {
                "id": req_id,
                "result": {"tools": self.discover_tools()},
            }

        # 工具调用请求
        if method == "tools/call":
            params = request.get("params", {})
            tool_name = params.get("name")
            arguments = params.get("arguments", {})

            if not tool_name:
                return {
                    "id": req_id,
                    "error": {"code": -32602, "message": "缺少工具名称"},
                }

            try:
                result = self.call_tool(tool_name, {"arguments": arguments})
                return {"id": req_id, "result": result}
            except AdapterError as e:
                return {
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": str(e)}],
                        "isError": True,
                    },
                }

        return {
            "id": req_id,
            "error": {"code": -32601, "message": f"未知方法: {method}"},
        }

    @staticmethod
    def _convert_type(value: Any, target_type: str) -> Any:
        """
        将值转换为目标类型。

        Args:
            value: 原始值
            target_type: 目标 JSON Schema 类型

        Returns:
            转换后的值
        """
        try:
            if target_type == "integer":
                return int(value)
            elif target_type == "number":
                return float(value)
            elif target_type == "boolean":
                if isinstance(value, str):
                    return value.lower() in ("true", "1", "yes")
                return bool(value)
            elif target_type == "string":
                return str(value)
        except (ValueError, TypeError):
            pass
        return value
