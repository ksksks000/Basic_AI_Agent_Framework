"""
任务调度器：管理任务队列、优先级调度、串行/并行执行、依赖管理和超时重试。
与 EventBus 集成，发布调度生命周期事件。
"""

import asyncio
import time
import uuid
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any, Callable, Coroutine

from core.event_bus.event_bus import EventBus, Event


class TaskPriority(IntEnum):
    """
    任务优先级，数值越大优先级越高。
    调度器按优先级从高到低选取任务执行。
    """
    LOW = 0
    NORMAL = 5
    HIGH = 10
    CRITICAL = 20


@dataclass
class Task:
    """
    调度任务，封装待执行的工作单元。
    """
    # 任务唯一标识
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    # 任务名称
    name: str = ""
    # 任务执行函数（同步或异步）
    callable: Callable = None
    # 传递给 callable 的位置参数
    args: tuple = ()
    # 传递给 callable 的关键字参数
    kwargs: dict = field(default_factory=dict)
    # 优先级
    priority: TaskPriority = TaskPriority.NORMAL
    # 依赖的任务 ID 列表，这些任务完成后才可执行
    depends_on: list[str] = field(default_factory=list)
    # 超时时间（秒），0 表示不限
    timeout: float = 0
    # 最大重试次数
    max_retries: int = 0
    # 当前已重试次数
    _retries: int = field(default=0, repr=False)
    # 任务创建时间
    created_at: float = field(default_factory=time.time)

    def __lt__(self, other: "Task") -> bool:
        """优先级队列比较：优先级高的排前面，同优先级按创建时间排序"""
        if self.priority != other.priority:
            return self.priority > other.priority
        return self.created_at < other.created_at


# 调度事件类型常量
SCHEDULER_EVENT_TASK_QUEUED = "scheduler.task.queued"
SCHEDULER_EVENT_TASK_STARTED = "scheduler.task.started"
SCHEDULER_EVENT_TASK_COMPLETED = "scheduler.task.completed"
SCHEDULER_EVENT_TASK_FAILED = "scheduler.task.failed"
SCHEDULER_EVENT_TASK_TIMEOUT = "scheduler.task.timeout"
SCHEDULER_EVENT_TASK_RETRIED = "scheduler.task.retried"


class Scheduler:
    """
    任务调度器，支持优先级队列、串行/并行执行、依赖管理和超时重试。

    使用方式：
        scheduler = Scheduler(event_bus=bus)
        task_id = scheduler.submit(my_func, args=(1, 2), priority=TaskPriority.HIGH)
        scheduler.run_all()  # 串行执行所有待执行任务
        # 或
        scheduler.run_all_parallel()  # 并行执行

    与 EventBus 集成，在任务生命周期的关键节点发布事件。
    """

    def __init__(
        self,
        event_bus: EventBus = None,
        default_timeout: float = 300,
        default_max_retries: int = 0,
    ):
        """
        Args:
            event_bus: 事件总线实例，用于发布调度事件
            default_timeout: 默认任务超时时间（秒）
            default_max_retries: 默认最大重试次数
        """
        self._event_bus = event_bus
        self._default_timeout = default_timeout
        self._default_max_retries = default_max_retries

        # 待执行任务队列（按优先级排序）
        self._queue: list[Task] = []
        # 已完成任务 {task_id: result}
        self._completed: dict[str, Any] = {}
        # 已失败任务 {task_id: exception}
        self._failed: dict[str, Exception] = {}
        # 正在执行的任务 {task_id: Task}
        self._running: dict[str, Task] = {}

    def submit(
        self,
        fn: Callable,
        args: tuple = (),
        kwargs: dict = None,
        name: str = "",
        priority: TaskPriority = TaskPriority.NORMAL,
        depends_on: list[str] = None,
        timeout: float = None,
        max_retries: int = None,
    ) -> str:
        """
        提交任务到调度队列。

        Args:
            fn: 任务执行函数
            args: 位置参数
            kwargs: 关键字参数
            name: 任务名称
            priority: 优先级
            depends_on: 依赖的任务 ID 列表
            timeout: 超时时间（秒），None 使用默认值
            max_retries: 最大重试次数，None 使用默认值

        Returns:
            任务 ID
        """
        task = Task(
            name=name or fn.__name__,
            callable=fn,
            args=args,
            kwargs=kwargs or {},
            priority=priority,
            depends_on=depends_on or [],
            timeout=timeout if timeout is not None else self._default_timeout,
            max_retries=max_retries if max_retries is not None else self._default_max_retries,
        )
        self._queue.append(task)
        # 保持队列按优先级排序
        self._queue.sort()

        self._emit(SCHEDULER_EVENT_TASK_QUEUED, {
            "task_id": task.id,
            "task_name": task.name,
            "priority": task.priority.name,
        })
        return task.id

    def run_all(self) -> dict[str, Any]:
        """
        串行执行队列中所有就绪的任务。
        任务按优先级顺序执行；依赖未完成的任务会被跳过。

        Returns:
            执行结果 {task_id: result_or_exception}
        """
        results = {}
        # 循环直到没有可执行的任务
        max_rounds = len(self._queue) + 10  # 防止无限循环
        for _ in range(max_rounds):
            ready_tasks = self._get_ready_tasks()
            if not ready_tasks:
                break
            for task in ready_tasks:
                self._queue.remove(task)
                result = self._execute_task(task)
                results[task.id] = result
        return results

    async def run_all_parallel(self, max_concurrency: int = 5) -> dict[str, Any]:
        """
        并行执行队列中所有就绪的任务。

        Args:
            max_concurrency: 最大并发数

        Returns:
            执行结果 {task_id: result_or_exception}
        """
        results = {}
        semaphore = asyncio.Semaphore(max_concurrency)

        async def _run_with_semaphore(task: Task):
            async with semaphore:
                return task, self._execute_task(task)

        # 收集所有就绪任务
        ready_tasks = self._get_ready_tasks()
        for task in ready_tasks:
            self._queue.remove(task)

        if not ready_tasks:
            return results

        # 构建协程并执行
        coroutines = [_run_with_semaphore(t) for t in ready_tasks]
        task_results = await asyncio.gather(*coroutines, return_exceptions=True)

        for item in task_results:
            if isinstance(item, Exception):
                continue
            task, result = item
            results[task.id] = result

        return results

    def _get_ready_tasks(self) -> list[Task]:
        """
        获取所有就绪的任务（依赖已满足的任务）。
        """
        ready = []
        for task in self._queue:
            if self._is_ready(task):
                ready.append(task)
        return ready

    def _is_ready(self, task: Task) -> bool:
        """检查任务的依赖是否都已满足"""
        for dep_id in task.depends_on:
            if dep_id not in self._completed and dep_id not in self._failed:
                return False
        return True

    def _execute_task(self, task: Task) -> Any:
        """
        执行单个任务，处理超时和重试逻辑。
        """
        self._running[task.id] = task
        self._emit(SCHEDULER_EVENT_TASK_STARTED, {
            "task_id": task.id,
            "task_name": task.name,
        })

        try:
            result = self._do_execute(task)
            self._completed[task.id] = result
            self._emit(SCHEDULER_EVENT_TASK_COMPLETED, {
                "task_id": task.id,
                "task_name": task.name,
            })
            del self._running[task.id]
            return result
        except Exception as e:
            del self._running[task.id]
            return self._handle_failure(task, e)

    def _do_execute(self, task: Task) -> Any:
        """实际执行任务函数，支持超时控制"""
        if task.timeout and task.timeout > 0:
            return self._execute_with_timeout(task)
        return task.callable(*task.args, **task.kwargs)

    def _execute_with_timeout(self, task: Task) -> Any:
        """带超时控制的执行"""
        import threading

        result_holder = [None]
        error_holder = [None]

        def _worker():
            try:
                result_holder[0] = task.callable(*task.args, **task.kwargs)
            except Exception as e:
                error_holder[0] = e

        thread = threading.Thread(target=_worker, daemon=True)
        thread.start()
        thread.join(timeout=task.timeout)

        if thread.is_alive():
            # 超时
            self._emit(SCHEDULER_EVENT_TASK_TIMEOUT, {
                "task_id": task.id,
                "task_name": task.name,
                "timeout": task.timeout,
            })
            raise TimeoutError(
                f"任务 {task.name}({task.id}) 执行超时（{task.timeout}s）"
            )

        if error_holder[0] is not None:
            raise error_holder[0]
        return result_holder[0]

    def _handle_failure(self, task: Task, error: Exception) -> Any:
        """处理任务失败，支持重试"""
        if task._retries < task.max_retries:
            task._retries += 1
            # 重新入队
            self._queue.append(task)
            self._queue.sort()
            self._emit(SCHEDULER_EVENT_TASK_RETRIED, {
                "task_id": task.id,
                "task_name": task.name,
                "retry_count": task._retries,
                "max_retries": task.max_retries,
                "error": str(error),
            })
            return error

        self._failed[task.id] = error
        self._emit(SCHEDULER_EVENT_TASK_FAILED, {
            "task_id": task.id,
            "task_name": task.name,
            "error": str(error),
        })
        return error

    def _emit(self, event_type: str, data: dict):
        """发布调度事件"""
        if self._event_bus:
            self._event_bus.publish(Event(
                type=event_type,
                data=data,
                source="scheduler",
            ))

    def cancel(self, task_id: str) -> bool:
        """
        取消队列中的待执行任务。

        Returns:
            是否成功取消
        """
        for task in self._queue:
            if task.id == task_id:
                self._queue.remove(task)
                return True
        return False

    @property
    def pending_count(self) -> int:
        """队列中待执行的任务数"""
        return len(self._queue)

    @property
    def completed_count(self) -> int:
        """已完成的任务数"""
        return len(self._completed)

    @property
    def failed_count(self) -> int:
        """已失败的任务数"""
        return len(self._failed)

    @property
    def running_count(self) -> int:
        """正在执行的任务数"""
        return len(self._running)

    def get_task_result(self, task_id: str) -> Any:
        """获取已完成任务的结果"""
        return self._completed.get(task_id)

    def clear(self):
        """清空队列和执行记录"""
        self._queue.clear()
        self._completed.clear()
        self._failed.clear()
        self._running.clear()

    def __repr__(self) -> str:
        return (
            f"Scheduler(pending={self.pending_count}, "
            f"running={self.running_count}, "
            f"completed={self.completed_count}, "
            f"failed={self.failed_count})"
        )
