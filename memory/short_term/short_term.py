"""
短期记忆模块。
基于滑动窗口的短期记忆管理，支持工作记忆、记忆衰减和容量限制。
"""

import time
import math
from collections import deque
from typing import Optional


class ShortTermMemory:
    """
    短期记忆管理器。
    实现基于滑动窗口的对话记忆，支持：
    - 滑动窗口：保留最近 N 轮对话
    - 工作记忆：存储当前任务的关键信息
    - 记忆衰减：基于时间和重要性加权
    - 容量限制：超限时自动淘汰低优先级记忆
    """

    def __init__(
        self,
        window_size: int = 10,
        working_memory_capacity: int = 20,
        decay_half_life: float = 3600.0,
        importance_threshold: float = 0.3,
    ):
        """
        初始化短期记忆。

        Args:
            window_size: 滑动窗口大小，保留最近 N 轮对话
            working_memory_capacity: 工作记忆容量上限
            decay_half_life: 记忆衰减半衰期（秒），默认 1 小时
            importance_threshold: 重要性阈值，低于此值的记忆会被优先淘汰
        """
        self.window_size = window_size
        self.working_memory_capacity = working_memory_capacity
        self.decay_half_life = decay_half_life
        self.importance_threshold = importance_threshold

        # 滑动窗口对话记忆：每项为 {"role": str, "content": str, "timestamp": float, "importance": float}
        self._conversation_window: deque[dict] = deque(maxlen=window_size)

        # 工作记忆：当前任务的关键信息，每项为 {"key": str, "content": str, "timestamp": float, "importance": float}
        self._working_memory: list[dict] = []

    # ── 滑动窗口对话管理 ──

    def add_message(self, role: str, content: str, importance: float = 0.5) -> None:
        """
        添加一条消息到滑动窗口。

        Args:
            role: 消息角色（user/assistant/system）
            content: 消息内容
            importance: 重要性评分 [0, 1]，默认 0.5
        """
        message = {
            "role": role,
            "content": content,
            "timestamp": time.time(),
            "importance": max(0.0, min(1.0, importance)),
        }
        self._conversation_window.append(message)

    def get_recent_messages(self, n: Optional[int] = None) -> list[dict]:
        """
        获取最近 N 条消息。

        Args:
            n: 获取条数，None 则返回窗口内所有消息

        Returns:
            消息列表（按时间升序）
        """
        messages = list(self._conversation_window)
        if n is not None:
            messages = messages[-n:]
        # 返回不含内部字段的消息
        return [{"role": m["role"], "content": m["content"]} for m in messages]

    def get_window_messages(self) -> list[dict]:
        """
        获取滑动窗口内所有消息（用于构造 LLM 上下文）。

        Returns:
            消息列表，格式兼容 Conversation.messages
        """
        return [{"role": m["role"], "content": m["content"]} for m in self._conversation_window]

    # ── 工作记忆管理 ──

    def add_working_memory(self, key: str, content: str, importance: float = 0.7) -> None:
        """
        添加工作记忆项。若 key 已存在则更新。

        Args:
            key: 记忆键名（如 "current_task", "user_preference"）
            content: 记忆内容
            importance: 重要性评分 [0, 1]
        """
        # 检查是否已存在同 key 的记忆
        for item in self._working_memory:
            if item["key"] == key:
                item["content"] = content
                item["timestamp"] = time.time()
                item["importance"] = max(0.0, min(1.0, importance))
                return

        # 新增记忆
        new_item = {
            "key": key,
            "content": content,
            "timestamp": time.time(),
            "importance": max(0.0, min(1.0, importance)),
        }

        # 检查容量限制
        if len(self._working_memory) >= self.working_memory_capacity:
            self._evict_working_memory()

        self._working_memory.append(new_item)

    def get_working_memory(self, key: Optional[str] = None) -> Optional[dict] | list[dict]:
        """
        获取工作记忆。

        Args:
            key: 指定键名则返回单项，None 则返回所有

        Returns:
            单项记忆或全部记忆列表
        """
        if key is not None:
            for item in self._working_memory:
                if item["key"] == key:
                    return {"key": item["key"], "content": item["content"]}
            return None
        return [{"key": item["key"], "content": item["content"]} for item in self._working_memory]

    def remove_working_memory(self, key: str) -> bool:
        """
        删除指定键的工作记忆。

        Returns:
            是否删除成功
        """
        for i, item in enumerate(self._working_memory):
            if item["key"] == key:
                self._working_memory.pop(i)
                return True
        return False

    # ── 记忆衰减 ──

    def compute_decay_score(self, item: dict) -> float:
        """
        计算记忆的衰减得分。
        使用指数衰减模型：score = importance * exp(-lambda * elapsed_time)
        其中 lambda = ln(2) / half_life

        Args:
            item: 包含 timestamp 和 importance 的记忆项

        Returns:
            衰减后的得分 [0, 1]
        """
        elapsed = time.time() - item["timestamp"]
        decay_lambda = math.log(2) / self.decay_half_life
        decay_factor = math.exp(-decay_lambda * elapsed)
        return item["importance"] * decay_factor

    def get_decayed_messages(self, min_score: Optional[float] = None) -> list[dict]:
        """
        获取经过衰减过滤后的对话消息。
        低于阈值的消息被过滤掉。

        Args:
            min_score: 最低衰减得分阈值，None 则使用 importance_threshold

        Returns:
            过滤后的消息列表
        """
        threshold = min_score if min_score is not None else self.importance_threshold
        result = []
        for item in self._conversation_window:
            score = self.compute_decay_score(item)
            if score >= threshold:
                result.append({"role": item["role"], "content": item["content"]})
        return result

    def get_decayed_working_memory(self, min_score: Optional[float] = None) -> list[dict]:
        """
        获取经过衰减过滤后的工作记忆。

        Args:
            min_score: 最低衰减得分阈值，None 则使用 importance_threshold

        Returns:
            过滤后的工作记忆列表
        """
        threshold = min_score if min_score is not None else self.importance_threshold
        result = []
        for item in self._working_memory:
            score = self.compute_decay_score(item)
            if score >= threshold:
                result.append({"key": item["key"], "content": item["content"]})
        return result

    # ── 容量限制与淘汰 ──

    def _evict_working_memory(self) -> None:
        """
        淘汰工作记忆中得分最低的项。
        策略：按衰减得分排序，移除得分最低的一项。
        """
        if not self._working_memory:
            return

        min_score = float("inf")
        min_index = 0
        for i, item in enumerate(self._working_memory):
            score = self.compute_decay_score(item)
            if score < min_score:
                min_score = score
                min_index = i

        self._working_memory.pop(min_index)

    def prune_expired(self, min_score: Optional[float] = None) -> int:
        """
        清理所有衰减得分低于阈值的记忆。

        Args:
            min_score: 最低得分阈值，None 则使用 importance_threshold

        Returns:
            清理的记忆数量
        """
        threshold = min_score if min_score is not None else self.importance_threshold

        # 清理工作记忆
        original_len = len(self._working_memory)
        self._working_memory = [
            item for item in self._working_memory
            if self.compute_decay_score(item) >= threshold
        ]
        pruned_count = original_len - len(self._working_memory)

        # 注意：滑动窗口由 deque 的 maxlen 自动管理，不做额外清理
        return pruned_count

    # ── 统计信息 ──

    @property
    def conversation_count(self) -> int:
        """当前对话窗口中的消息数量"""
        return len(self._conversation_window)

    @property
    def working_memory_count(self) -> int:
        """当前工作记忆数量"""
        return len(self._working_memory)

    def clear(self) -> None:
        """清空所有短期记忆"""
        self._conversation_window.clear()
        self._working_memory.clear()

    def __repr__(self) -> str:
        return (
            f"ShortTermMemory("
            f"conversation={self.conversation_count}/{self.window_size}, "
            f"working_memory={self.working_memory_count}/{self.working_memory_capacity})"
        )
