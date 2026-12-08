"""
WebSocket 客户端：实现 WebSocket 协议的客户端功能，
包括自动重连、消息队列。
"""

import json
import time
import asyncio
import logging
from collections import deque
from typing import Any, Callable
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)

# 尝试导入 websockets 库
try:
    import websockets
    HAS_WEBSOCKETS = True
except ImportError:
    HAS_WEBSOCKETS = False
    logger.warning("[WebSocketClient] websockets 库未安装，WebSocket 功能不可用。请运行: pip install websockets")


@dataclass
class WSMessage:
    """
    WebSocket 消息封装。

    Attributes:
        type: 消息类型
        data: 消息数据
        timestamp: 消息时间戳
    """
    type: str
    data: Any = None
    timestamp: float = field(default_factory=time.time)

    def to_dict(self) -> dict:
        """转换为字典格式"""
        return {"type": self.type, "data": self.data, "timestamp": self.timestamp}

    @classmethod
    def from_dict(cls, data: dict) -> "WSMessage":
        """从字典创建 WSMessage"""
        return cls(
            type=data.get("type", ""),
            data=data.get("data"),
            timestamp=data.get("timestamp", time.time()),
        )


class WebSocketClient:
    """
    WebSocket 客户端。

    功能：
    - 连接管理（连接、断开、自动重连）
    - 消息发送与接收
    - 消息队列（离线消息缓存）
    - 心跳检测

    使用示例：
        client = WebSocketClient(uri="ws://localhost:8765")
        client.on_message("chat", handler=lambda msg: print(msg))
        # 异步连接
        # await client.connect()
        # await client.send({"type": "chat", "data": "hello"})
    """

    def __init__(
        self,
        uri: str = "ws://localhost:8765",
        auto_reconnect: bool = True,
        reconnect_interval: float = 5.0,
        max_reconnect_attempts: int = 10,
        message_queue_size: int = 1000,
        ping_interval: float = 20.0,
    ):
        """
        初始化 WebSocket 客户端。

        Args:
            uri: WebSocket 服务端 URI
            auto_reconnect: 是否自动重连
            reconnect_interval: 重连间隔（秒）
            max_reconnect_attempts: 最大重连次数
            message_queue_size: 消息队列最大容量
            ping_interval: 心跳间隔（秒）
        """
        if not HAS_WEBSOCKETS:
            raise RuntimeError("websockets 库未安装，请运行: pip install websockets")

        self.uri = uri
        self.auto_reconnect = auto_reconnect
        self.reconnect_interval = reconnect_interval
        self.max_reconnect_attempts = max_reconnect_attempts
        self.ping_interval = ping_interval

        # 连接状态
        self._websocket = None
        self._connected = False
        self._reconnect_count = 0

        # 消息队列
        self._send_queue: deque[dict] = deque(maxlen=message_queue_size)
        self._receive_queue: deque[WSMessage] = deque(maxlen=message_queue_size)

        # 消息处理器
        self._message_handlers: dict[str, Callable] = {}

        # 统计
        self._messages_sent = 0
        self._messages_received = 0

    def on_message(self, message_type: str, handler: Callable[[WSMessage], Any]):
        """
        注册消息处理器。

        Args:
            message_type: 消息类型
            handler: 处理函数，签名为 handler(message: WSMessage) -> Any
        """
        self._message_handlers[message_type] = handler

    async def connect(self) -> bool:
        """
        连接到 WebSocket 服务端。

        Returns:
            是否连接成功
        """
        try:
            self._websocket = await websockets.connect(
                self.uri,
                ping_interval=self.ping_interval,
            )
            self._connected = True
            self._reconnect_count = 0
            logger.info(f"[WSClient] 已连接到: {self.uri}")

            # 发送队列中的待发消息
            await self._flush_send_queue()

            return True
        except Exception as e:
            logger.error(f"[WSClient] 连接失败: {e}")
            self._connected = False
            return False

    async def disconnect(self):
        """断开与服务端的连接"""
        self._connected = False
        if self._websocket:
            await self._websocket.close()
            self._websocket = None
        logger.info("[WSClient] 已断开连接")

    async def send(self, message: dict):
        """
        发送消息到服务端。

        如果当前未连接，消息将加入发送队列等待连接后发送。

        Args:
            message: 消息字典，应包含 "type" 和 "data" 字段
        """
        if self._connected and self._websocket:
            try:
                await self._websocket.send(json.dumps(message, ensure_ascii=False))
                self._messages_sent += 1
            except Exception as e:
                logger.error(f"[WSClient] 发送消息失败: {e}")
                self._connected = False
                # 发送失败，加入队列等待重连后发送
                self._send_queue.append(message)
                if self.auto_reconnect:
                    await self._try_reconnect()
        else:
            # 未连接，加入队列
            self._send_queue.append(message)
            logger.warning(f"[WSClient] 未连接，消息已加入队列 (队列长度: {len(self._send_queue)})")
            if self.auto_reconnect:
                await self._try_reconnect()

    async def receive(self) -> WSMessage | None:
        """
        从接收队列中获取一条消息。

        Returns:
            WSMessage 对象，队列为空时返回 None
        """
        if self._receive_queue:
            return self._receive_queue.popleft()
        return None

    async def listen(self):
        """
        持续监听服务端消息。

        此方法会阻塞运行，直到连接断开。
        如果启用了自动重连，断开后会尝试重新连接。
        """
        while True:
            if not self._connected:
                if self.auto_reconnect:
                    reconnected = await self._try_reconnect()
                    if not reconnected:
                        break
                else:
                    break

            try:
                async for raw_message in self._websocket:
                    self._messages_received += 1
                    try:
                        data = json.loads(raw_message)
                        ws_msg = WSMessage.from_dict(data)
                        self._receive_queue.append(ws_msg)

                        # 分发给处理器
                        handler = self._message_handlers.get(ws_msg.type)
                        if handler:
                            handler(ws_msg)
                    except json.JSONDecodeError:
                        logger.warning(f"[WSClient] 收到无效 JSON 消息")
            except websockets.exceptions.ConnectionClosed:
                logger.warning("[WSClient] 连接已断开")
                self._connected = False

                if self.auto_reconnect:
                    reconnected = await self._try_reconnect()
                    if not reconnected:
                        break
                else:
                    break
            except Exception as e:
                logger.error(f"[WSClient] 监听异常: {e}")
                self._connected = False
                break

    async def _try_reconnect(self) -> bool:
        """
        尝试重新连接。

        Returns:
            是否重连成功
        """
        while self._reconnect_count < self.max_reconnect_attempts:
            self._reconnect_count += 1
            logger.info(
                f"[WSClient] 尝试重连 ({self._reconnect_count}/{self.max_reconnect_attempts})..."
            )

            await asyncio.sleep(self.reconnect_interval)

            if await self.connect():
                return True

        logger.error(f"[WSClient] 重连失败，已达到最大重试次数 {self.max_reconnect_attempts}")
        return False

    async def _flush_send_queue(self):
        """发送队列中的待发消息"""
        while self._send_queue and self._connected:
            message = self._send_queue.popleft()
            try:
                await self._websocket.send(json.dumps(message, ensure_ascii=False))
                self._messages_sent += 1
            except Exception as e:
                logger.error(f"[WSClient] 队列消息发送失败: {e}")
                self._send_queue.appendleft(message)
                break

    @property
    def is_connected(self) -> bool:
        """是否已连接"""
        return self._connected

    @property
    def pending_messages(self) -> int:
        """待发送的消息数量"""
        return len(self._send_queue)

    @property
    def queued_messages(self) -> int:
        """接收队列中的消息数量"""
        return len(self._receive_queue)

    @property
    def stats(self) -> dict:
        """客户端统计信息"""
        return {
            "uri": self.uri,
            "connected": self._connected,
            "reconnect_count": self._reconnect_count,
            "messages_sent": self._messages_sent,
            "messages_received": self._messages_received,
            "pending_messages": self.pending_messages,
            "queued_messages": self.queued_messages,
        }
