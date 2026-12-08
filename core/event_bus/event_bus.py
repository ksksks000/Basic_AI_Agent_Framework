"""
事件总线：实现发布/订阅模式，支持同步事件分发、类型过滤和历史记录。
组件间通过 EventBus 解耦，调度器、生命周期管理器等均通过事件通信。
"""

import time
from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class Event:
    """
    事件对象，封装事件类型、数据和时间戳。
    """
    # 事件类型，用于过滤和路由
    type: str
    # 事件携带的数据
    data: Any = None
    # 事件创建时间戳
    timestamp: float = field(default_factory=time.time)
    # 事件来源标识
    source: str = ""

    def __repr__(self) -> str:
        return (
            f"Event(type={self.type!r}, source={self.source!r}, "
            f"timestamp={self.timestamp:.3f})"
        )


# 回调函数类型：接收 Event 对象
EventHandler = Callable[[Event], None]


class _Subscription:
    """
    订阅句柄，用于取消订阅时引用。
    """

    def __init__(self, bus: "EventBus", event_type: str | None, handler: EventHandler):
        self.bus = bus
        self.event_type = event_type
        self.handler = handler

    def unsubscribe(self):
        """取消此订阅"""
        self.bus._remove_subscription(self)


class EventBus:
    """
    事件总线，提供发布/订阅模式的事件分发。

    特性：
    - 同步事件分发：publish 时立即调用所有匹配的处理器
    - 事件类型过滤：订阅时可指定只接收特定类型的事件
    - 事件历史记录：保留最近的事件，供后续查询
    - 通配符订阅：订阅时 event_type=None 表示接收所有事件
    """

    def __init__(self, history_size: int = 100):
        """
        Args:
            history_size: 事件历史记录最大条数，0 表示不记录
        """
        # 按事件类型分组的处理器列表，None 键存储通配订阅
        self._handlers: dict[str | None, list[EventHandler]] = {}
        # 事件历史记录
        self._history: list[Event] = []
        self._history_size = history_size

    def subscribe(
        self, handler: EventHandler, event_type: str | None = None
    ) -> _Subscription:
        """
        订阅事件。

        Args:
            handler: 事件处理回调函数
            event_type: 订阅的事件类型，None 表示订阅所有事件

        Returns:
            订阅句柄，可用于取消订阅
        """
        if event_type not in self._handlers:
            self._handlers[event_type] = []
        self._handlers[event_type].append(handler)
        return _Subscription(self, event_type, handler)

    def _remove_subscription(self, subscription: _Subscription):
        """内部方法：移除订阅"""
        handlers = self._handlers.get(subscription.event_type)
        if handlers and subscription.handler in handlers:
            handlers.remove(subscription.handler)
            if not handlers:
                del self._handlers[subscription.event_type]

    def unsubscribe(self, handler: EventHandler, event_type: str | None = None):
        """
        直接通过处理器和事件类型取消订阅。

        Args:
            handler: 要移除的事件处理回调
            event_type: 对应的事件类型
        """
        handlers = self._handlers.get(event_type)
        if handlers and handler in handlers:
            handlers.remove(handler)
            if not handlers:
                del self._handlers[event_type]

    def publish(self, event: Event):
        """
        发布事件，同步调用所有匹配的处理器。

        按以下顺序分发：
        1. 特定类型订阅的处理器
        2. 通配订阅（event_type=None）的处理器

        处理器中的异常会被捕获，不会影响其他处理器的执行。

        Args:
            event: 要发布的事件对象
        """
        # 记录事件历史
        if self._history_size > 0:
            self._history.append(event)
            if len(self._history) > self._history_size:
                self._history = self._history[-self._history_size:]

        # 调用特定类型的处理器
        type_handlers = self._handlers.get(event.type, [])
        self._dispatch_to_handlers(event, type_handlers)

        # 调用通配订阅的处理器
        wildcard_handlers = self._handlers.get(None, [])
        self._dispatch_to_handlers(event, wildcard_handlers)

    def _dispatch_to_handlers(self, event: Event, handlers: list[EventHandler]):
        """将事件分发给一组处理器，捕获单个处理器的异常"""
        for handler in handlers:
            try:
                handler(event)
            except Exception as e:
                # 处理器异常不影响其他处理器
                print(
                    f"[EventBus] 处理器 {handler.__name__} 处理事件 "
                    f"{event.type!r} 时出错: {e}"
                )

    def get_history(
        self, event_type: str | None = None, limit: int = 50
    ) -> list[Event]:
        """
        查询事件历史记录。

        Args:
            event_type: 按事件类型过滤，None 表示不过滤
            limit: 返回的最大条数

        Returns:
            匹配的事件列表，按时间倒序
        """
        if event_type is None:
            return list(reversed(self._history[-limit:]))

        filtered = [e for e in self._history if e.type == event_type]
        return list(reversed(filtered[-limit:]))

    def clear_history(self):
        """清空事件历史记录"""
        self._history.clear()

    @property
    def handler_count(self) -> int:
        """当前注册的处理器总数"""
        return sum(len(handlers) for handlers in self._handlers.values())

    def __repr__(self) -> str:
        type_counts = {
            k: len(v) for k, v in self._handlers.items() if v
        }
        return (
            f"EventBus(handlers={self.handler_count}, "
            f"history={len(self._history)}, "
            f"subscriptions={type_counts})"
        )
