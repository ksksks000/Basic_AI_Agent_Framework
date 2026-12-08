"""
协议模块：提供 MCP 协议和 IM 通信协议的实现。
"""

from protocols.mcp import MCPServer, MCPClient
from protocols.im import IMAdapter, WebSocketIMAdapter

__all__ = ["MCPProtocol", "IMProtocol", "MCPServer", "MCPClient", "IMAdapter", "WebSocketIMAdapter"]


# 协议类型别名
MCPProtocol = MCPServer
IMProtocol = IMAdapter
