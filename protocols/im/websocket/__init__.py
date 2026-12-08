"""
WebSocket 通信模块：提供 WebSocket 协议的服务端和客户端实现。
"""

from protocols.im.websocket.server import WebSocketServer
from protocols.im.websocket.client import WebSocketClient, WSMessage

__all__ = ["WebSocketServer", "WebSocketClient", "WSMessage"]
