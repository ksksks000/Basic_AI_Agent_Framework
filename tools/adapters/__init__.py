"""
工具适配器模块：提供统一的工具适配接口，支持 MCP 和 OpenAI 等多种协议格式。
"""

from tools.adapters.base_adapter import ToolAdapter, AdapterError
from tools.adapters.mcp_adapter import MCPAdapter
from tools.adapters.openai_adapter import OpenAIAdapter

__all__ = ["ToolAdapter", "AdapterError", "MCPAdapter", "OpenAIAdapter"]
