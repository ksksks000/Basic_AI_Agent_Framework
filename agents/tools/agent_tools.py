"""
Agent 专属工具管理模块：工具权限控制、使用统计、结果缓存。
核心功能：
  - 工具权限控制（不同 Agent 可用不同工具）
  - 工具使用统计（调用次数、成功率、平均耗时）
  - 工具结果缓存（相同参数缓存结果，减少重复调用）
"""

import hashlib
import json
import time
from collections import defaultdict
from typing import Optional

from tools.registry import ToolRegistry, global_registry


class ToolUsageStats:
    """
    工具使用统计：记录每个工具的调用次数、成功率、平均耗时。
    """

    def __init__(self):
        # 工具名 -> 统计数据
        self._stats: dict[str, dict] = defaultdict(lambda: {
            "call_count": 0,
            "success_count": 0,
            "fail_count": 0,
            "total_duration_ms": 0.0,
        })

    def record(self, tool_name: str, success: bool, duration_ms: float) -> None:
        """
        记录一次工具调用。

        Args:
            tool_name: 工具名称
            success: 是否成功
            duration_ms: 调用耗时（毫秒）
        """
        stats = self._stats[tool_name]
        stats["call_count"] += 1
        if success:
            stats["success_count"] += 1
        else:
            stats["fail_count"] += 1
        stats["total_duration_ms"] += duration_ms

    def get_stats(self, tool_name: str) -> dict:
        """
        获取指定工具的统计数据。

        Returns:
            {
                "call_count": int,
                "success_count": int,
                "fail_count": int,
                "success_rate": float,
                "avg_duration_ms": float,
            }
        """
        stats = self._stats.get(tool_name)
        if not stats or stats["call_count"] == 0:
            return {
                "call_count": 0,
                "success_count": 0,
                "fail_count": 0,
                "success_rate": 0.0,
                "avg_duration_ms": 0.0,
            }

        call_count = stats["call_count"]
        return {
            "call_count": call_count,
            "success_count": stats["success_count"],
            "fail_count": stats["fail_count"],
            "success_rate": round(stats["success_count"] / call_count, 4),
            "avg_duration_ms": round(stats["total_duration_ms"] / call_count, 2),
        }

    def get_all_stats(self) -> dict[str, dict]:
        """获取所有工具的统计数据"""
        return {name: self.get_stats(name) for name in self._stats}

    def reset(self, tool_name: str = None) -> None:
        """重置统计数据"""
        if tool_name:
            self._stats.pop(tool_name, None)
        else:
            self._stats.clear()

    def __repr__(self) -> str:
        return f"ToolUsageStats(tools={len(self._stats)})"


class ToolResultCache:
    """
    工具结果缓存：相同参数的调用直接返回缓存结果，减少重复调用。
    采用 LRU 策略，支持 TTL 过期。
    """

    def __init__(self, max_size: int = 100, ttl_seconds: float = 300.0):
        """
        Args:
            max_size: 最大缓存条目数
            ttl_seconds: 缓存过期时间（秒），默认5分钟
        """
        self.max_size = max_size
        self.ttl_seconds = ttl_seconds
        self._cache: dict[str, dict] = {}  # key -> {"result": str, "timestamp": float}
        self._access_order: list[str] = []  # LRU 追踪

    def _make_key(self, tool_name: str, kwargs: dict) -> str:
        """生成缓存键"""
        # 将工具名和参数序列化后取哈希
        raw = json.dumps({"tool": tool_name, "args": kwargs}, sort_keys=True, ensure_ascii=False)
        return hashlib.md5(raw.encode("utf-8")).hexdigest()

    def get(self, tool_name: str, kwargs: dict) -> Optional[str]:
        """
        从缓存获取结果。

        Returns:
            缓存的结果，如果未命中或已过期则返回 None
        """
        key = self._make_key(tool_name, kwargs)
        entry = self._cache.get(key)

        if entry is None:
            return None

        # 检查是否过期
        if time.time() - entry["timestamp"] > self.ttl_seconds:
            self._remove(key)
            return None

        # 更新访问顺序（LRU）
        if key in self._access_order:
            self._access_order.remove(key)
        self._access_order.append(key)

        return entry["result"]

    def put(self, tool_name: str, kwargs: dict, result: str) -> None:
        """
        将结果存入缓存。
        """
        key = self._make_key(tool_name, kwargs)

        # 如果已存在，先移除旧的
        if key in self._cache:
            self._remove(key)

        # 超出容量时移除最久未使用的
        while len(self._cache) >= self.max_size:
            oldest_key = self._access_order.pop(0)
            self._cache.pop(oldest_key, None)

        self._cache[key] = {
            "result": result,
            "timestamp": time.time(),
        }
        self._access_order.append(key)

    def _remove(self, key: str) -> None:
        """移除指定缓存条目"""
        self._cache.pop(key, None)
        if key in self._access_order:
            self._access_order.remove(key)

    def invalidate(self, tool_name: str = None) -> int:
        """
        使缓存失效。

        Args:
            tool_name: 指定工具名则只清除该工具的缓存，None 则清空全部

        Returns:
            清除的条目数
        """
        if tool_name is None:
            count = len(self._cache)
            self._cache.clear()
            self._access_order.clear()
            return count

        # 清除指定工具的缓存（需要遍历，因为 key 是哈希值）
        # 这里采用简单策略：清空全部缓存
        count = len(self._cache)
        self._cache.clear()
        self._access_order.clear()
        return count

    @property
    def size(self) -> int:
        return len(self._cache)

    @property
    def hit_rate_info(self) -> dict:
        """获取缓存命中率信息（由 AgentToolManager 维护）"""
        return {
            "size": self.size,
            "max_size": self.max_size,
            "ttl_seconds": self.ttl_seconds,
        }

    def __repr__(self) -> str:
        return f"ToolResultCache(size={self.size}/{self.max_size})"


class AgentToolManager:
    """
    Agent 专属工具管理器，封装工具权限控制、使用统计和结果缓存。

    使用方式：
        # 创建管理器
        manager = AgentToolManager(
            agent_name="Researcher",
            allowed_tools=["web_search", "get_current_time"],
        )

        # 执行工具（自动权限检查、统计、缓存）
        result = manager.execute_tool("web_search", query="AI发展历史")

        # 查看统计
        stats = manager.get_tool_stats("web_search")
    """

    def __init__(
        self,
        agent_name: str = "",
        allowed_tools: list[str] = None,
        tool_registry: ToolRegistry = None,
        enable_cache: bool = True,
        cache_max_size: int = 100,
        cache_ttl_seconds: float = 300.0,
    ):
        """
        Args:
            agent_name: Agent 名称
            allowed_tools: 允许使用的工具列表，None 表示允许所有工具
            tool_registry: 工具注册中心，默认使用全局注册中心
            enable_cache: 是否启用结果缓存
            cache_max_size: 缓存最大条目数
            cache_ttl_seconds: 缓存过期时间（秒）
        """
        self.agent_name = agent_name
        self._allowed_tools: Optional[list[str]] = allowed_tools
        self._registry = tool_registry or global_registry
        self._stats = ToolUsageStats()
        self._cache = ToolResultCache(
            max_size=cache_max_size,
            ttl_seconds=cache_ttl_seconds,
        ) if enable_cache else None
        self._enable_cache = enable_cache

        # 缓存命中统计
        self._cache_hits = 0
        self._cache_misses = 0

    def execute_tool(self, tool_name: str, **kwargs) -> str:
        """
        执行工具，自动进行权限检查、统计和缓存。

        Args:
            tool_name: 工具名称
            **kwargs: 工具参数

        Returns:
            工具执行结果

        Raises:
            PermissionError: 工具不在允许列表中
        """
        # 权限检查
        if not self.is_tool_allowed(tool_name):
            error_msg = (
                f"Agent '{self.agent_name}' 无权使用工具 '{tool_name}'。"
                f"允许的工具: {self._allowed_tools}"
            )
            self._stats.record(tool_name, success=False, duration_ms=0.0)
            return f"[Permission Error] {error_msg}"

        # 缓存检查
        if self._enable_cache and self._cache is not None:
            cached_result = self._cache.get(tool_name, kwargs)
            if cached_result is not None:
                self._cache_hits += 1
                # 缓存命中也记录统计
                self._stats.record(tool_name, success=True, duration_ms=0.0)
                return cached_result
            self._cache_misses += 1

        # 执行工具
        start_time = time.time()
        result = self._registry.execute_tool(tool_name, **kwargs)
        duration_ms = (time.time() - start_time) * 1000

        # 判断是否成功（简单判断：结果不以错误前缀开头）
        success = not result.startswith("[Tool Error]")

        # 记录统计
        self._stats.record(tool_name, success=success, duration_ms=duration_ms)

        # 缓存成功结果
        if self._enable_cache and self._cache is not None and success:
            self._cache.put(tool_name, kwargs, result)

        return result

    def is_tool_allowed(self, tool_name: str) -> bool:
        """
        检查工具是否在允许列表中。

        Args:
            tool_name: 工具名称

        Returns:
            是否允许使用
        """
        if self._allowed_tools is None:
            # 未设置允许列表，默认允许所有
            return True
        return tool_name in self._allowed_tools

    def get_allowed_tools(self) -> list[str]:
        """获取当前 Agent 允许使用的工具列表"""
        if self._allowed_tools is None:
            return self._registry.tool_names
        return list(self._allowed_tools)

    def set_allowed_tools(self, tools: list[str]) -> None:
        """设置允许使用的工具列表"""
        self._allowed_tools = tools

    def grant_tool(self, tool_name: str) -> None:
        """授予使用某个工具的权限"""
        if self._allowed_tools is not None and tool_name not in self._allowed_tools:
            self._allowed_tools.append(tool_name)

    def revoke_tool(self, tool_name: str) -> None:
        """撤销使用某个工具的权限"""
        if self._allowed_tools is not None and tool_name in self._allowed_tools:
            self._allowed_tools.remove(tool_name)

    def get_tool_stats(self, tool_name: str) -> dict:
        """获取指定工具的使用统计"""
        return self._stats.get_stats(tool_name)

    def get_all_stats(self) -> dict[str, dict]:
        """获取所有工具的使用统计"""
        return self._stats.get_all_stats()

    def get_cache_stats(self) -> dict:
        """获取缓存统计信息"""
        if not self._enable_cache or self._cache is None:
            return {"enabled": False}

        total_requests = self._cache_hits + self._cache_misses
        hit_rate = self._cache_hits / total_requests if total_requests > 0 else 0.0

        return {
            "enabled": True,
            "size": self._cache.size,
            "max_size": self._cache.max_size,
            "hits": self._cache_hits,
            "misses": self._cache_misses,
            "hit_rate": round(hit_rate, 4),
        }

    def clear_cache(self) -> int:
        """清空缓存，返回清除的条目数"""
        if self._cache is None:
            return 0
        return self._cache.invalidate()

    def reset_stats(self) -> None:
        """重置使用统计"""
        self._stats.reset()
        self._cache_hits = 0
        self._cache_misses = 0

    def get_tools_schema(self) -> list[dict]:
        """
        获取当前 Agent 允许使用的工具的 OpenAI Function Calling 格式 Schema。
        """
        all_schemas = self._registry.get_all_tools_schema()
        if self._allowed_tools is None:
            return all_schemas

        allowed_set = set(self._allowed_tools)
        return [s for s in all_schemas if s.get("function", {}).get("name") in allowed_set]

    def __repr__(self) -> str:
        allowed = self.get_allowed_tools()
        return (
            f"AgentToolManager(agent={self.agent_name}, "
            f"allowed_tools={len(allowed)}, "
            f"cache={'on' if self._enable_cache else 'off'})"
        )
