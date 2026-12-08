"""
MCP 协议服务端：实现 MCP（Model Context Protocol）协议的服务端功能，
包括工具注册与发现、请求处理与响应。
"""

import json
import logging
import time
from typing import Any, Callable
from dataclasses import dataclass, field

from tools.registry import ToolRegistry, ToolDefinition

logger = logging.getLogger(__name__)


@dataclass
class MCPRequest:
    """
    MCP 协议请求封装。

    Attributes:
        id: 请求 ID
        method: 请求方法
        params: 请求参数
    """
    id: str | int | None = None
    method: str = ""
    params: dict = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict) -> "MCPRequest":
        """从字典创建 MCPRequest"""
        return cls(
            id=data.get("id"),
            method=data.get("method", ""),
            params=data.get("params", {}),
        )


@dataclass
class MCPResponse:
    """
    MCP 协议响应封装。

    Attributes:
        id: 对应请求的 ID
        result: 成功时的结果
        error: 失败时的错误信息
    """
    id: str | int | None = None
    result: Any = None
    error: dict | None = None

    def to_dict(self) -> dict:
        """转换为字典格式"""
        resp = {"id": self.id}
        if self.error is not None:
            resp["error"] = self.error
        else:
            resp["result"] = self.result
        return resp


class MCPServer:
    """
    MCP 协议服务端。

    功能：
    - 工具注册与发现
    - 请求处理与响应
    - 通知推送
    - 连接管理

    MCP 协议核心方法：
    - initialize: 初始化连接
    - tools/list: 列出可用工具
    - tools/call: 调用工具
    - ping: 心跳检测
    """

    def __init__(
        self,
        name: str = "mcp-server",
        version: str = "1.0.0",
        registry: ToolRegistry | None = None,
    ):
        """
        初始化 MCP 服务端。

        Args:
            name: 服务端名称
            version: 服务端版本
            registry: 工具注册中心，若为 None 则使用全局注册中心
        """
        self.name = name
        self.version = version

        if registry is None:
            from tools.registry import global_registry
            self.registry = global_registry
        else:
            self.registry = registry

        # 请求处理器映射
        self._handlers: dict[str, Callable] = {
            "initialize": self._handle_initialize,
            "ping": self._handle_ping,
            "tools/list": self._handle_tools_list,
            "tools/call": self._handle_tools_call,
        }

        # 连接的客户端列表
        self._clients: dict[str, dict] = {}

        # 服务端状态
        self._initialized = False
        self._request_count = 0

    def register_handler(self, method: str, handler: Callable[[MCPRequest], MCPResponse]):
        """
        注册自定义请求处理器。

        Args:
            method: 方法名称
            handler: 处理函数，接收 MCPRequest，返回 MCPResponse
        """
        self._handlers[method] = handler
        logger.info(f"[MCPServer] 注册处理器: {method}")

    def handle_request(self, raw_request: dict) -> dict:
        """
        处理 MCP 协议请求。

        Args:
            raw_request: 原始请求字典

        Returns:
            响应字典
        """
        self._request_count += 1
        request = MCPRequest.from_dict(raw_request)

        method = request.method
        handler = self._handlers.get(method)

        if handler is None:
            logger.warning(f"[MCPServer] 未知方法: {method}")
            return MCPResponse(
                id=request.id,
                error={"code": -32601, "message": f"未知方法: {method}"},
            ).to_dict()

        try:
            response = handler(request)
            return response.to_dict()
        except Exception as e:
            logger.error(f"[MCPServer] 处理请求失败: {method} - {e}")
            return MCPResponse(
                id=request.id,
                error={"code": -32603, "message": f"内部错误: {e}"},
            ).to_dict()

    def _handle_initialize(self, request: MCPRequest) -> MCPResponse:
        """处理 initialize 请求"""
        self._initialized = True
        client_info = request.params.get("clientInfo", {})
        client_id = client_info.get("name", f"client-{len(self._clients)}")

        # 记录客户端
        self._clients[client_id] = {
            "info": client_info,
            "connected_at": time.time(),
        }

        logger.info(f"[MCPServer] 客户端初始化: {client_id}")

        return MCPResponse(
            id=request.id,
            result={
                "protocolVersion": "2024-11-05",
                "capabilities": {
                    "tools": {"listChanged": True},
                },
                "serverInfo": {
                    "name": self.name,
                    "version": self.version,
                },
            },
        )

    def _handle_ping(self, request: MCPRequest) -> MCPResponse:
        """处理 ping 请求"""
        return MCPResponse(id=request.id, result={"status": "ok"})

    def _handle_tools_list(self, request: MCPRequest) -> MCPResponse:
        """处理 tools/list 请求"""
        tools = []
        for tool_name in self.registry.tool_names:
            tool_def = self.registry.get_tool(tool_name)
            if tool_def:
                tools.append({
                    "name": tool_def.name,
                    "description": tool_def.description,
                    "inputSchema": tool_def.parameters,
                })

        return MCPResponse(id=request.id, result={"tools": tools})

    def _handle_tools_call(self, request: MCPRequest) -> MCPResponse:
        """处理 tools/call 请求"""
        tool_name = request.params.get("name", "")
        arguments = request.params.get("arguments", {})

        if not tool_name:
            return MCPResponse(
                id=request.id,
                error={"code": -32602, "message": "缺少工具名称"},
            )

        tool_def = self.registry.get_tool(tool_name)
        if tool_def is None:
            return MCPResponse(
                id=request.id,
                error={
                    "code": -32602,
                    "message": f"工具 '{tool_name}' 不存在。可用工具: {self.registry.tool_names}",
                },
            )

        # 执行工具
        try:
            result = tool_def.execute(**arguments)
            is_error = result.startswith("[Tool Error]") or result.startswith("[Error]")

            return MCPResponse(
                id=request.id,
                result={
                    "content": [{"type": "text", "text": result}],
                    "isError": is_error,
                },
            )
        except Exception as e:
            return MCPResponse(
                id=request.id,
                result={
                    "content": [{"type": "text", "text": f"[Tool Error] {e}"}],
                    "isError": True,
                },
            )

    def register_tool(self, func: Callable, name: str | None = None, description: str | None = None):
        """
        在服务端注册工具。

        Args:
            func: 工具函数
            name: 工具名称
            description: 工具描述
        """
        self.registry.register_function(func, name=name, description=description)
        logger.info(f"[MCPServer] 注册工具: {name or func.__name__}")

    def notify_tools_changed(self) -> dict:
        """
        生成工具列表变更通知。

        Returns:
            通知消息字典
        """
        return {
            "method": "notifications/tools/list_changed",
            "params": {},
        }

    @property
    def client_count(self) -> int:
        """当前连接的客户端数量"""
        return len(self._clients)

    @property
    def stats(self) -> dict:
        """服务端统计信息"""
        return {
            "name": self.name,
            "version": self.version,
            "initialized": self._initialized,
            "client_count": self.client_count,
            "tool_count": self.registry.tool_count,
            "request_count": self._request_count,
        }
