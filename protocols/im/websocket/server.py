"""
WebSocket 服务端：实现 WebSocket 协议的服务端功能，
包括消息广播、连接管理。
"""

import json
import time
import logging
import asyncio
from typing import Any, Callable
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)

# 尝试导入 websockets 库
try:
    import websockets
    from websockets.server import serve as ws_serve
    HAS_WEBSOCKETS = True
except ImportError:
    HAS_WEBSOCKETS = False
    logger.warning("[WebSocketServer] websockets 库未安装，WebSocket 功能不可用。请运行: pip install websockets")


@dataclass
class WSClientInfo:
    """
    WebSocket 客户端连接信息。

    Attributes:
        client_id: 客户端唯一标识
        websocket: WebSocket 连接对象
        connected_at: 连接时间戳
        metadata: 客户端元数据
    """
    client_id: str
    websocket: Any = None
    connected_at: float = 0.0
    metadata: dict = field(default_factory=dict)


class WebSocketServer:
    """
    WebSocket 服务端。

    功能：
    - WebSocket 连接管理（接受连接、断开处理）
    - 消息广播（向所有/指定客户端发送消息）
    - 消息路由（根据消息类型分发给不同处理器）
    - 心跳检测

    使用示例：
        server = WebSocketServer(host="0.0.0.0", port=8765)
        server.on_message("chat", handler=lambda msg: print(msg))
        # 异步启动
        # await server.start()
    """

    def __init__(
        self,
        host: str = "0.0.0.0",
        port: int = 8765,
        ping_interval: float = 20.0,
        ping_timeout: float = 30.0,
        max_connections: int = 100,
    ):
        """
        初始化 WebSocket 服务端。

        Args:
            host: 监听地址
            port: 监听端口
            ping_interval: 心跳间隔（秒）
            ping_timeout: 心跳超时（秒）
            max_connections: 最大连接数
        """
        if not HAS_WEBSOCKETS:
            raise RuntimeError("websockets 库未安装，请运行: pip install websockets")

        self.host = host
        self.port = port
        self.ping_interval = ping_interval
        self.ping_timeout = ping_timeout
        self.max_connections = max_connections

        # 连接的客户端
        self._clients: dict[str, WSClientInfo] = {}
        self._client_counter = 0

        # 消息处理器映射
        self._message_handlers: dict[str, Callable] = {}

        # 服务端状态
        self._running = False
        self._server = None

        # 消息统计
        self._messages_received = 0
        self._messages_sent = 0

    def on_message(self, message_type: str, handler: Callable[[dict, str], Any]):
        """
        注册消息处理器。

        Args:
            message_type: 消息类型
            handler: 处理函数，签名为 handler(message: dict, client_id: str) -> Any
        """
        self._message_handlers[message_type] = handler
        logger.info(f"[WSServer] 注册消息处理器: {message_type}")

    def on_connect(self, handler: Callable[[str], Any]):
        """
        注册连接事件处理器。

        Args:
            handler: 处理函数，签名为 handler(client_id: str) -> Any
        """
        self._message_handlers["__connect__"] = handler

    def on_disconnect(self, handler: Callable[[str], Any]):
        """
        注册断开事件处理器。

        Args:
            handler: 处理函数，签名为 handler(client_id: str) -> Any
        """
        self._message_handlers["__disconnect__"] = handler

    async def _handle_connection(self, websocket, path: str = ""):
        """
        处理新的 WebSocket 连接。

        Args:
            websocket: WebSocket 连接对象
            path: 连接路径
        """
        if len(self._clients) >= self.max_connections:
            await websocket.close(1008, "超过最大连接数")
            return

        self._client_counter += 1
        client_id = f"client-{self._client_counter}"

        client_info = WSClientInfo(
            client_id=client_id,
            websocket=websocket,
            connected_at=time.time(),
        )
        self._clients[client_id] = client_info

        logger.info(f"[WSServer] 客户端连接: {client_id} (当前连接数: {len(self._clients)})")

        # 触发连接事件
        connect_handler = self._message_handlers.get("__connect__")
        if connect_handler:
            try:
                connect_handler(client_id)
            except Exception as e:
                logger.error(f"[WSServer] 连接处理器异常: {e}")

        try:
            async for raw_message in websocket:
                self._messages_received += 1
                try:
                    message = json.loads(raw_message)
                    await self._route_message(message, client_id)
                except json.JSONDecodeError:
                    await self._send_to_client(client_id, {
                        "type": "error",
                        "data": {"message": "无效的 JSON 消息"},
                    })
        except websockets.exceptions.ConnectionClosed:
            pass
        finally:
            # 清理连接
            del self._clients[client_id]
            logger.info(f"[WSServer] 客户端断开: {client_id} (当前连接数: {len(self._clients)})")

            # 触发断开事件
            disconnect_handler = self._message_handlers.get("__disconnect__")
            if disconnect_handler:
                try:
                    disconnect_handler(client_id)
                except Exception as e:
                    logger.error(f"[WSServer] 断开处理器异常: {e}")

    async def _route_message(self, message: dict, client_id: str):
        """
        路由消息到对应的处理器。

        Args:
            message: 解析后的消息字典
            client_id: 发送消息的客户端 ID
        """
        msg_type = message.get("type", "")
        handler = self._message_handlers.get(msg_type)

        if handler:
            try:
                result = handler(message, client_id)
                # 如果处理器返回了响应，发送给客户端
                if result is not None:
                    await self._send_to_client(client_id, {
                        "type": f"{msg_type}_response",
                        "data": result,
                    })
            except Exception as e:
                logger.error(f"[WSServer] 消息处理器异常 ({msg_type}): {e}")
                await self._send_to_client(client_id, {
                    "type": "error",
                    "data": {"message": f"处理消息时出错: {e}"},
                })
        else:
            logger.warning(f"[WSServer] 未注册的消息类型: {msg_type}")
            await self._send_to_client(client_id, {
                "type": "error",
                "data": {"message": f"未知的消息类型: {msg_type}"},
            })

    async def _send_to_client(self, client_id: str, message: dict):
        """
        向指定客户端发送消息。

        Args:
            client_id: 目标客户端 ID
            message: 消息字典
        """
        client = self._clients.get(client_id)
        if client and client.websocket:
            try:
                await client.websocket.send(json.dumps(message, ensure_ascii=False))
                self._messages_sent += 1
            except Exception as e:
                logger.error(f"[WSServer] 发送消息失败 ({client_id}): {e}")

    async def broadcast(self, message: dict, exclude: str | None = None):
        """
        向所有客户端广播消息。

        Args:
            message: 消息字典
            exclude: 排除的客户端 ID
        """
        for client_id, client in list(self._clients.items()):
            if client_id != exclude:
                await self._send_to_client(client_id, message)

    async def send_to(self, client_id: str, message: dict):
        """
        向指定客户端发送消息。

        Args:
            client_id: 目标客户端 ID
            message: 消息字典
        """
        await self._send_to_client(client_id, message)

    async def start(self):
        """启动 WebSocket 服务端"""
        self._running = True
        logger.info(f"[WSServer] 启动服务: ws://{self.host}:{self.port}")

        async with ws_serve(
            self._handle_connection,
            self.host,
            self.port,
            ping_interval=self.ping_interval,
            ping_timeout=self.ping_timeout,
        ) as server:
            self._server = server
            await asyncio.Future()  # 永久运行

    async def stop(self):
        """停止 WebSocket 服务端"""
        self._running = False
        if self._server:
            self._server.close()
            await self._server.wait_closed()
        logger.info("[WSServer] 服务已停止")

    def run_sync(self):
        """同步方式启动服务端（阻塞运行）"""
        asyncio.run(self.start())

    @property
    def client_count(self) -> int:
        """当前连接的客户端数量"""
        return len(self._clients)

    @property
    def client_ids(self) -> list[str]:
        """当前连接的客户端 ID 列表"""
        return list(self._clients.keys())

    @property
    def stats(self) -> dict:
        """服务端统计信息"""
        return {
            "host": self.host,
            "port": self.port,
            "running": self._running,
            "client_count": self.client_count,
            "messages_received": self._messages_received,
            "messages_sent": self._messages_sent,
        }
