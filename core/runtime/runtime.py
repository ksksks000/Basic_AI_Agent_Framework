"""
运行时管理器：管理 Agent 的运行时环境，包括状态管理、执行上下文、超时控制，
以及与 Scheduler 和 EventBus 的集成。
"""

import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from core.event_bus.event_bus import EventBus, Event


class RuntimeState(Enum):
    """
    运行时状态。
    状态转换：idle → running → stopped
    """
    IDLE = "idle"
    RUNNING = "running"
    STOPPED = "stopped"


# 运行时事件类型
RUNTIME_EVENT_STARTED = "runtime.started"
RUNTIME_EVENT_STOPPED = "runtime.stopped"
RUNTIME_EVENT_TASK_SUBMITTED = "runtime.task.submitted"
RUNTIME_EVENT_TASK_COMPLETED = "runtime.task.completed"
RUNTIME_EVENT_TASK_FAILED = "runtime.task.failed"
RUNTIME_EVENT_TIMEOUT = "runtime.timeout"


@dataclass
class ExecutionContext:
    """
    执行上下文，记录当前任务和执行历史。
    """
    # 当前任务 ID
    current_task_id: str | None = None
    # 当前任务描述
    current_task_name: str = ""
    # 任务开始时间
    task_start_time: float | None = None
    # 执行历史记录
    history: list[dict] = field(default_factory=list)
    # 最大历史记录条数
    max_history: int = 100

    def record(self, entry: dict):
        """记录一条执行历史"""
        self.history.append(entry)
        if len(self.history) > self.max_history:
            self.history = self.history[-self.max_history:]

    @property
    def elapsed(self) -> float:
        """当前任务已执行时间（秒）"""
        if self.task_start_time is None:
            return 0.0
        return time.time() - self.task_start_time


class Runtime:
    """
    Agent 运行时管理器，管理运行状态、执行上下文和超时控制。

    功能：
    - 运行时状态管理（idle/running/stopped）
    - 执行上下文（当前任务、执行历史）
    - 超时控制
    - 与 Scheduler 和 EventBus 的集成点

    使用方式：
        runtime = Runtime(event_bus=bus)
        runtime.start()
        task_id = runtime.submit_task("处理用户请求", agent.run, args=("你好",))
        runtime.stop()
    """

    def __init__(
        self,
        event_bus: EventBus = None,
        scheduler=None,
        default_timeout: float = 300,
    ):
        """
        Args:
            event_bus: 事件总线实例
            scheduler: 调度器实例（core.scheduler.Scheduler）
            default_timeout: 默认超时时间（秒）
        """
        self._event_bus = event_bus
        self._scheduler = scheduler
        self._default_timeout = default_timeout

        # 运行时状态
        self._state = RuntimeState.IDLE
        # 执行上下文
        self._context = ExecutionContext()
        # 运行时 ID
        self._id: str = uuid.uuid4().hex[:12]
        # 启动时间
        self._start_time: float | None = None
        # 停止时间
        self._stop_time: float | None = None

    @property
    def state(self) -> RuntimeState:
        """当前运行时状态"""
        return self._state

    @property
    def context(self) -> ExecutionContext:
        """当前执行上下文"""
        return self._context

    @property
    def runtime_id(self) -> str:
        """运行时唯一标识"""
        return self._id

    @property
    def uptime(self) -> float:
        """运行时长（秒），未启动返回 0"""
        if self._start_time is None:
            return 0.0
        end = self._stop_time or time.time()
        return end - self._start_time

    def start(self):
        """
        启动运行时，状态从 idle/stopped 转为 running。
        """
        if self._state == RuntimeState.RUNNING:
            return

        self._state = RuntimeState.RUNNING
        self._start_time = time.time()
        self._stop_time = None

        self._emit(RUNTIME_EVENT_STARTED, {
            "runtime_id": self._id,
            "start_time": self._start_time,
        })

    def stop(self):
        """
        停止运行时，状态转为 stopped。
        """
        if self._state != RuntimeState.RUNNING:
            return

        self._state = RuntimeState.STOPPED
        self._stop_time = time.time()

        self._emit(RUNTIME_EVENT_STOPPED, {
            "runtime_id": self._id,
            "stop_time": self._stop_time,
            "uptime": self.uptime,
        })

    def submit_task(
        self,
        name: str,
        fn,
        args: tuple = (),
        kwargs: dict = None,
        timeout: float = None,
    ) -> str:
        """
        提交任务到运行时环境。

        如果配置了调度器，则委托给调度器执行；
        否则直接同步执行。

        Args:
            name: 任务名称
            fn: 任务函数
            args: 位置参数
            kwargs: 关键字参数
            timeout: 超时时间（秒）

        Returns:
            任务 ID
        """
        if self._state != RuntimeState.RUNNING:
            raise RuntimeError("运行时未启动，无法提交任务")

        task_id = uuid.uuid4().hex[:12]
        timeout = timeout or self._default_timeout

        # 更新执行上下文
        self._context.current_task_id = task_id
        self._context.current_task_name = name
        self._context.task_start_time = time.time()

        self._emit(RUNTIME_EVENT_TASK_SUBMITTED, {
            "task_id": task_id,
            "task_name": name,
            "timeout": timeout,
        })

        # 如果有调度器，委托执行
        if self._scheduler:
            return self._submit_to_scheduler(task_id, name, fn, args, kwargs, timeout)

        # 否则直接同步执行
        return self._execute_directly(task_id, name, fn, args, kwargs, timeout)

    def _submit_to_scheduler(
        self, task_id: str, name: str, fn, args, kwargs, timeout
    ) -> str:
        """委托给调度器执行任务"""
        from core.scheduler.scheduler import TaskPriority

        scheduler_task_id = self._scheduler.submit(
            fn=fn,
            args=args,
            kwargs=kwargs or {},
            name=name,
            timeout=timeout,
        )
        # 记录映射关系
        self._context.record({
            "task_id": task_id,
            "scheduler_task_id": scheduler_task_id,
            "name": name,
            "submitted_at": time.time(),
            "status": "submitted_to_scheduler",
        })
        return task_id

    def _execute_directly(
        self, task_id: str, name: str, fn, args, kwargs, timeout
    ) -> str:
        """直接同步执行任务，带超时控制"""
        import threading

        result_holder = [None]
        error_holder = [None]

        def _worker():
            try:
                result_holder[0] = fn(*args, **(kwargs or {}))
            except Exception as e:
                error_holder[0] = e

        thread = threading.Thread(target=_worker, daemon=True)
        thread.start()
        thread.join(timeout=timeout)

        elapsed = self._context.elapsed

        if thread.is_alive():
            # 超时
            self._emit(RUNTIME_EVENT_TIMEOUT, {
                "task_id": task_id,
                "task_name": name,
                "timeout": timeout,
                "elapsed": elapsed,
            })
            self._context.record({
                "task_id": task_id,
                "name": name,
                "status": "timeout",
                "timeout": timeout,
                "elapsed": elapsed,
            })
            self._clear_current_task()
            return task_id

        if error_holder[0] is not None:
            self._emit(RUNTIME_EVENT_TASK_FAILED, {
                "task_id": task_id,
                "task_name": name,
                "error": str(error_holder[0]),
                "elapsed": elapsed,
            })
            self._context.record({
                "task_id": task_id,
                "name": name,
                "status": "failed",
                "error": str(error_holder[0]),
                "elapsed": elapsed,
            })
            self._clear_current_task()
            return task_id

        self._emit(RUNTIME_EVENT_TASK_COMPLETED, {
            "task_id": task_id,
            "task_name": name,
            "elapsed": elapsed,
        })
        self._context.record({
            "task_id": task_id,
            "name": name,
            "status": "completed",
            "elapsed": elapsed,
        })
        self._clear_current_task()
        return task_id

    def _clear_current_task(self):
        """清除当前任务信息"""
        self._context.current_task_id = None
        self._context.current_task_name = ""
        self._context.task_start_time = None

    def get_history(self, limit: int = 50) -> list[dict]:
        """
        获取执行历史记录。

        Args:
            limit: 返回的最大条数

        Returns:
            历史记录列表，按时间倒序
        """
        return list(reversed(self._context.history[-limit:]))

    def check_timeout(self) -> bool:
        """
        检查当前任务是否超时。

        Returns:
            是否超时
        """
        if self._context.task_start_time is None:
            return False
        elapsed = self._context.elapsed
        return elapsed > self._default_timeout

    def _emit(self, event_type: str, data: dict):
        """发布运行时事件"""
        if self._event_bus:
            self._event_bus.publish(Event(
                type=event_type,
                data=data,
                source="runtime",
            ))

    def __repr__(self) -> str:
        return (
            f"Runtime(id={self._id}, state={self._state.value}, "
            f"uptime={self.uptime:.1f}s, "
            f"history={len(self._context.history)})"
        )
