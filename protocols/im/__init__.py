"""
即时通信协议模块：提供 IM（Instant Messaging）通信的适配器接口。
"""

from protocols.im.websocket import WebSocketServer, WebSocketClient

# IM 适配器基类
import logging
from abc import ABC, abstractmethod
from typing import Any, Callable

logger = logging.getLogger(__name__)


class IMAdapter(ABC):
    """
    IM 适配器基类，定义统一的即时通信接口。

    所有具体的 IM 实现（WebSocket、HTTP 长轮询等）均需继承此基类。
    """

    @abstractmethod
    async def connect(self, **kwargs) -> bool:
        """建立连接"""
        ...

    @abstractmethod
    async def disconnect(self):
        """断开连接"""
        ...

    @abstractmethod
    async def send(self, message: dict) -> bool:
        """发送消息"""
        ...

    @abstractmethod
    async def receive(self) -> dict | None:
        """接收消息"""
        ...

    @abstractmethod
    def on_message(self, message_type: str, handler: Callable) -> None:
        """注册消息处理器"""
        ...

    @property
    @abstractmethod
    def is_connected(self) -> bool:
        """是否已连接"""
        ...


class WebSocketIMAdapter(IMAdapter):
    """
    基于 WebSocket 的 IM 适配器实现。

    将 WebSocket 客户端封装为统一的 IM 适配器接口。
    """

    def __init__(self, uri: str = "ws://localhost:8765", **kwargs):
        """
        初始化 WebSocket IM 适配器。

        Args:
            uri: WebSocket 服务端 URI
            **kwargs: 传递给 WebSocketClient 的额外参数
        """
        try:
            self._client = WebSocketClient(uri=uri, **kwargs)
        except RuntimeError:
            self._client = None
            logger.warning("[WebSocketIMAdapter] WebSocket 不可用")

    async def connect(self, **kwargs) -> bool:
        """建立 WebSocket 连接"""
        if self._client is None:
            return False
        return await self._client.connect()

    async def disconnect(self):
        """断开 WebSocket 连接"""
        if self._client:
            await self._client.disconnect()

    async def send(self, message: dict) -> bool:
        """通过 WebSocket 发送消息"""
        if self._client is None:
            return False
        await self._client.send(message)
        return True

    async def receive(self) -> dict | None:
        """从 WebSocket 接收消息"""
        if self._client is None:
            return None
        ws_msg = await self._client.receive()
        return ws_msg.to_dict() if ws_msg else None

    def on_message(self, message_type: str, handler: Callable) -> None:
        """注册 WebSocket 消息处理器"""
        if self._client:
            self._client.on_message(message_type, handler)

    @property
    def is_connected(self) -> bool:
        """是否已连接"""
        return self._client.is_connected if self._client else False


__all__ = ["IMAdapter", "WebSocketIMAdapter", "WebSocketServer", "WebSocketClient"]
