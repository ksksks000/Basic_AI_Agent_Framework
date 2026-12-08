"""
MCP 协议客户端：实现 MCP（Model Context Protocol）协议的客户端功能，
包括工具调用、连接管理。
"""

import json
import time
import logging
from typing import Any, Callable
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


@dataclass
class MCPConnectionConfig:
    """
    MCP 连接配置。

    Attributes:
        server_url: 服务端 URL
        timeout: 请求超时时间（秒）
        retry_count: 连接重试次数
        retry_delay: 重试间隔（秒）
    """
    server_url: str = ""
    timeout: float = 30.0
    retry_count: int = 3
    retry_delay: float = 1.0


class MCPClient:
    """
    MCP 协议客户端。

    功能：
    - 工具发现与调用
    - 连接管理（初始化、心跳、重连）
    - 请求/响应处理

    使用示例：
        client = MCPClient()
        client.connect({"protocolVersion": "2024-11-05", "clientInfo": {"name": "my-client"}})
        tools = client.list_tools()
        result = client.call_tool("calculator", {"expression": "1+2"})
    """

    def __init__(self, config: MCPConnectionConfig | None = None):
        """
        初始化 MCP 客户端。

        Args:
            config: 连接配置，若为 None 则使用默认配置
        """
        self.config = config or MCPConnectionConfig()
        self._connected = False
        self._server_info: dict = {}
        self._tools_cache: list[dict] = []
        self._request_id = 0
        self._message_handler: Callable[[dict], dict] | None = None

    def set_message_handler(self, handler: Callable[[dict], dict]):
        """
        设置消息处理器（用于与实际传输层对接）。

        消息处理器接收请求字典，返回响应字典。
        在本地模式下可直接对接 MCPServer.handle_request。

        Args:
            handler: 消息处理函数
        """
        self._message_handler = handler

    def _send_request(self, method: str, params: dict | None = None) -> dict:
        """
        发送 MCP 请求并获取响应。

        Args:
            method: 请求方法
            params: 请求参数

        Returns:
            响应字典

        Raises:
            RuntimeError: 未设置消息处理器或未连接时抛出
        """
        if self._message_handler is None:
            raise RuntimeError("未设置消息处理器，请先调用 set_message_handler")

        self._request_id += 1
        request = {
            "id": self._request_id,
            "method": method,
            "params": params or {},
        }

        response = self._message_handler(request)

        # 检查响应错误
        if "error" in response:
            error = response["error"]
            logger.error(f"[MCPClient] 请求失败: {method} - {error}")

        return response

    def connect(self, client_info: dict | None = None) -> dict:
        """
        初始化与服务端的连接。

        Args:
            client_info: 客户端信息，格式:
                {
                    "protocolVersion": "2024-11-05",
                    "clientInfo": {"name": "client-name", "version": "1.0.0"}
                }

        Returns:
            初始化响应，包含服务端能力和信息
        """
        params = client_info or {
            "protocolVersion": "2024-11-05",
            "clientInfo": {"name": "mcp-python-client", "version": "1.0.0"},
        }

        response = self._send_request("initialize", params)

        if "result" in response:
            self._connected = True
            self._server_info = response["result"]
            logger.info(f"[MCPClient] 已连接到服务端: {self._server_info.get('serverInfo', {})}")
            # 连接后自动获取工具列表
            self.list_tools()

        return response

    def disconnect(self):
        """断开与服务端的连接"""
        self._connected = False
        self._server_info = {}
        self._tools_cache = []
        logger.info("[MCPClient] 已断开连接")

    def ping(self) -> bool:
        """
        发送心跳检测。

        Returns:
            服务端是否正常响应
        """
        try:
            response = self._send_request("ping")
            return "result" in response and response["result"].get("status") == "ok"
        except Exception as e:
            logger.warning(f"[MCPClient] 心跳检测失败: {e}")
            return False

    def list_tools(self) -> list[dict]:
        """
        获取服务端可用工具列表。

        Returns:
            工具描述列表，每个元素包含 name, description, inputSchema
        """
        response = self._send_request("tools/list")

        if "result" in response:
            self._tools_cache = response["result"].get("tools", [])
            logger.info(f"[MCPClient] 发现 {len(self._tools_cache)} 个工具")

        return self._tools_cache

    def call_tool(self, tool_name: str, arguments: dict | None = None) -> dict:
        """
        调用服务端工具。

        Args:
            tool_name: 工具名称
            arguments: 工具参数字典

        Returns:
            工具调用结果，格式:
            {
                "content": [{"type": "text", "text": "结果"}],
                "isError": false
            }
        """
        params = {
            "name": tool_name,
            "arguments": arguments or {},
        }

        response = self._send_request("tools/call", params)

        if "error" in response:
            return {
                "content": [{"type": "text", "text": f"调用失败: {response['error']}"}],
                "isError": True,
            }

        return response.get("result", {
            "content": [{"type": "text", "text": "无响应结果"}],
            "isError": True,
        })

    def get_tool(self, tool_name: str) -> dict | None:
        """
        从缓存中获取指定工具的描述。

        Args:
            tool_name: 工具名称

        Returns:
            工具描述字典，不存在则返回 None
        """
        for tool in self._tools_cache:
            if tool.get("name") == tool_name:
                return tool
        return None

    @property
    def is_connected(self) -> bool:
        """是否已连接"""
        return self._connected

    @property
    def server_info(self) -> dict:
        """服务端信息"""
        return self._server_info

    @property
    def available_tools(self) -> list[str]:
        """可用工具名称列表"""
        return [t.get("name", "") for t in self._tools_cache]

    @property
    def stats(self) -> dict:
        """客户端统计信息"""
        return {
            "connected": self._connected,
            "server_info": self._server_info.get("serverInfo", {}),
            "tool_count": len(self._tools_cache),
            "request_count": self._request_id,
        }
