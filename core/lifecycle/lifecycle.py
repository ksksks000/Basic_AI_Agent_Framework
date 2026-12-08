"""
生命周期管理器：管理组件的生命周期状态、优雅关闭、健康检查和依赖管理。
组件通过 LifecycleManager 统一管理，确保按正确顺序初始化和关闭。
"""

import time
from enum import Enum
from typing import Any, Callable

from core.event_bus.event_bus import EventBus, Event


class LifecycleState(Enum):
    """
    组件生命周期状态。
    状态转换：init → ready → running → stopping → stopped
    """
    INIT = "init"
    READY = "ready"
    RUNNING = "running"
    STOPPING = "stopping"
    STOPPED = "stopped"


# 生命周期事件类型
LIFECYCLE_EVENT_STATE_CHANGED = "lifecycle.state.changed"
LIFECYCLE_EVENT_HEALTH_CHECK = "lifecycle.health_check"
LIFECYCLE_EVENT_SHUTDOWN = "lifecycle.shutdown"


class ComponentInfo:
    """
    注册组件的信息，包含状态、依赖和回调。
    """

    def __init__(
        self,
        name: str,
        instance: Any,
        init_fn: Callable = None,
        shutdown_fn: Callable = None,
        health_check_fn: Callable = None,
        depends_on: list[str] = None,
    ):
        self.name = name
        self.instance = instance
        self.init_fn = init_fn
        self.shutdown_fn = shutdown_fn
        self.health_check_fn = health_check_fn
        self.depends_on = depends_on or []
        self.state = LifecycleState.INIT
        self.last_health_check: dict | None = None
        self.error: Exception | None = None

    def __repr__(self) -> str:
        return (
            f"ComponentInfo(name={self.name!r}, state={self.state.value}, "
            f"depends_on={self.depends_on})"
        )


class LifecycleManager:
    """
    生命周期管理器，统一管理组件的初始化、运行和关闭。

    功能：
    - 组件注册与依赖管理：按依赖拓扑排序初始化
    - 状态管理：跟踪每个组件的生命周期状态
    - 优雅关闭：按依赖逆序关闭组件
    - 健康检查：定期或按需检查组件健康状态

    使用方式：
        lm = LifecycleManager(event_bus=bus)
        lm.register("llm", llm_client, init_fn=llm_client.initialize,
                     shutdown_fn=llm_client.close)
        lm.register("agent", agent, depends_on=["llm"])
        lm.startup()   # 按依赖顺序初始化所有组件
        lm.shutdown()  # 按依赖逆序关闭所有组件
    """

    def __init__(self, event_bus: EventBus = None):
        """
        Args:
            event_bus: 事件总线实例，用于发布生命周期事件
        """
        self._event_bus = event_bus
        # 注册的组件 {name: ComponentInfo}
        self._components: dict[str, ComponentInfo] = {}

    def register(
        self,
        name: str,
        instance: Any,
        init_fn: Callable = None,
        shutdown_fn: Callable = None,
        health_check_fn: Callable = None,
        depends_on: list[str] = None,
    ):
        """
        注册组件到生命周期管理器。

        Args:
            name: 组件名称，全局唯一
            instance: 组件实例
            init_fn: 初始化回调，无参数，返回 None
            shutdown_fn: 关闭回调，无参数，返回 None
            health_check_fn: 健康检查回调，返回 bool 或 dict
            depends_on: 依赖的组件名称列表
        """
        if name in self._components:
            raise ValueError(f"组件 {name!r} 已注册")

        # 验证依赖是否存在
        for dep in (depends_on or []):
            if dep not in self._components:
                raise ValueError(
                    f"组件 {name!r} 的依赖 {dep!r} 尚未注册，"
                    f"请先注册依赖组件"
                )

        component = ComponentInfo(
            name=name,
            instance=instance,
            init_fn=init_fn,
            shutdown_fn=shutdown_fn,
            health_check_fn=health_check_fn,
            depends_on=depends_on or [],
        )
        self._components[name] = component

    def startup(self):
        """
        按依赖拓扑排序初始化所有组件。
        将所有组件状态从 INIT 推进到 RUNNING。
        """
        order = self._topological_sort()

        for name in order:
            comp = self._components[name]
            try:
                # 执行初始化回调
                if comp.init_fn:
                    comp.init_fn()
                comp.state = LifecycleState.READY
                self._emit_state_changed(comp, LifecycleState.INIT, LifecycleState.READY)

                # 推进到 RUNNING
                comp.state = LifecycleState.RUNNING
                self._emit_state_changed(comp, LifecycleState.READY, LifecycleState.RUNNING)

            except Exception as e:
                comp.error = e
                comp.state = LifecycleState.STOPPED
                self._emit_state_changed(comp, LifecycleState.INIT, LifecycleState.STOPPED)
                raise RuntimeError(
                    f"组件 {name!r} 初始化失败: {e}"
                ) from e

    def shutdown(self, timeout: float = 30):
        """
        优雅关闭所有组件，按依赖逆序执行。

        Args:
            timeout: 关闭超时时间（秒）
        """
        self._emit(LIFECYCLE_EVENT_SHUTDOWN, {"timeout": timeout})

        # 按依赖逆序关闭
        order = self._topological_sort()
        shutdown_order = list(reversed(order))

        start_time = time.time()
        for name in shutdown_order:
            comp = self._components[name]
            if comp.state not in (LifecycleState.RUNNING, LifecycleState.READY):
                continue

            comp.state = LifecycleState.STOPPING
            self._emit_state_changed(comp, LifecycleState.RUNNING, LifecycleState.STOPPING)

            try:
                if comp.shutdown_fn:
                    comp.shutdown_fn()
                comp.state = LifecycleState.STOPPED
                self._emit_state_changed(comp, LifecycleState.STOPPING, LifecycleState.STOPPED)
            except Exception as e:
                comp.error = e
                comp.state = LifecycleState.STOPPED
                self._emit_state_changed(comp, LifecycleState.STOPPING, LifecycleState.STOPPED)

            # 超时检查
            if time.time() - start_time > timeout:
                print(f"[LifecycleManager] 关闭超时（{timeout}s），剩余组件将被强制停止")
                break

        # 将所有仍在运行/停止中的组件标记为已停止
        for comp in self._components.values():
            if comp.state not in (LifecycleState.STOPPED, LifecycleState.INIT):
                comp.state = LifecycleState.STOPPED

    def health_check(self) -> dict[str, dict]:
        """
        执行所有组件的健康检查。

        Returns:
            各组件的健康状态 {name: {"healthy": bool, "details": ...}}
        """
        results = {}
        for name, comp in self._components.items():
            if comp.health_check_fn:
                try:
                    check_result = comp.health_check_fn()
                    if isinstance(check_result, dict):
                        results[name] = check_result
                    else:
                        results[name] = {"healthy": bool(check_result)}
                except Exception as e:
                    results[name] = {"healthy": False, "error": str(e)}
            else:
                # 没有健康检查函数，根据状态判断
                results[name] = {
                    "healthy": comp.state == LifecycleState.RUNNING,
                    "state": comp.state.value,
                }
            comp.last_health_check = results[name]

        self._emit(LIFECYCLE_EVENT_HEALTH_CHECK, {"results": results})
        return results

    def get_component(self, name: str) -> Any:
        """
        获取注册的组件实例。

        Args:
            name: 组件名称

        Returns:
            组件实例，不存在则返回 None
        """
        comp = self._components.get(name)
        return comp.instance if comp else None

    def get_component_state(self, name: str) -> LifecycleState | None:
        """获取组件的当前生命周期状态"""
        comp = self._components.get(name)
        return comp.state if comp else None

    def _topological_sort(self) -> list[str]:
        """
        对组件按依赖关系进行拓扑排序。
        使用 Kahn 算法，确保被依赖的组件先初始化。
        """
        # 计算入度
        in_degree: dict[str, int] = {name: 0 for name in self._components}
        # 邻接表：被依赖者 → 依赖者
        adjacency: dict[str, list[str]] = {name: [] for name in self._components}

        for name, comp in self._components.items():
            for dep in comp.depends_on:
                if dep in self._components:
                    adjacency[dep].append(name)
                    in_degree[name] += 1

        # 入度为 0 的节点入队
        queue = [name for name, deg in in_degree.items() if deg == 0]
        result = []

        while queue:
            # 按名称排序保证确定性
            queue.sort()
            current = queue.pop(0)
            result.append(current)

            for neighbor in adjacency[current]:
                in_degree[neighbor] -= 1
                if in_degree[neighbor] == 0:
                    queue.append(neighbor)

        if len(result) != len(self._components):
            remaining = set(self._components) - set(result)
            raise RuntimeError(
                f"组件依赖存在循环，无法排序。涉及组件: {remaining}"
            )

        return result

    def _emit_state_changed(
        self, comp: ComponentInfo, old_state: LifecycleState, new_state: LifecycleState
    ):
        """发布状态变更事件"""
        self._emit(LIFECYCLE_EVENT_STATE_CHANGED, {
            "component": comp.name,
            "old_state": old_state.value,
            "new_state": new_state.value,
        })

    def _emit(self, event_type: str, data: dict):
        """发布生命周期事件"""
        if self._event_bus:
            self._event_bus.publish(Event(
                type=event_type,
                data=data,
                source="lifecycle",
            ))

    @property
    def component_names(self) -> list[str]:
        """所有注册组件的名称列表"""
        return list(self._components.keys())

    @property
    def all_running(self) -> bool:
        """所有组件是否都在运行状态"""
        return all(
            comp.state == LifecycleState.RUNNING
            for comp in self._components.values()
        )

    def __repr__(self) -> str:
        states = {
            name: comp.state.value for name, comp in self._components.items()
        }
        return f"LifecycleManager(components={states})"
