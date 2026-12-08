"""
长期记忆模块。
基于文件持久化的长期记忆管理，支持记忆索引、检索、合并与压缩。
"""

import json
import uuid
import time
from datetime import datetime
from pathlib import Path
from typing import Optional


class LongTermMemory:
    """
    长期记忆管理器。
    实现基于 JSON 文件的持久化存储，支持：
    - 文件持久化：记忆自动保存到磁盘
    - 记忆索引：按主题、时间、重要性建立索引
    - 记忆检索：关键词 + 时间范围组合检索
    - 记忆合并与压缩：合并相似记忆，压缩冗余内容
    """

    def __init__(self, storage_dir: str = None):
        """
        初始化长期记忆。

        Args:
            storage_dir: 存储目录路径，默认为 data/long_term_memory/
        """
        if storage_dir is None:
            storage_dir = str(
                Path(__file__).resolve().parent.parent.parent / "data" / "long_term_memory"
            )
        self.storage_dir = Path(storage_dir)
        self.storage_dir.mkdir(parents=True, exist_ok=True)

        # 记忆索引文件路径
        self._index_file = self.storage_dir / "index.json"
        # 记忆数据目录
        self._memories_dir = self.storage_dir / "memories"
        self._memories_dir.mkdir(parents=True, exist_ok=True)

        # 内存中的索引缓存
        self._index: dict = self._load_index()

    # ── 索引管理 ──

    def _load_index(self) -> dict:
        """
        从磁盘加载记忆索引。

        Returns:
            索引字典，结构为：
            {
                "by_topic": {topic: [memory_id, ...]},
                "by_time": {date_str: [memory_id, ...]},
                "by_importance": {level: [memory_id, ...]},
                "entries": {memory_id: {summary, topic, importance, timestamp, ...}}
            }
        """
        if self._index_file.exists():
            try:
                with open(self._index_file, "r", encoding="utf-8") as f:
                    return json.load(f)
            except (json.JSONDecodeError, IOError):
                pass

        # 初始化空索引
        return {
            "by_topic": {},
            "by_time": {},
            "by_importance": {},
            "entries": {},
        }

    def _save_index(self) -> None:
        """将索引保存到磁盘"""
        with open(self._index_file, "w", encoding="utf-8") as f:
            json.dump(self._index, f, ensure_ascii=False, indent=2)

    def _update_index(self, memory_id: str, entry: dict) -> None:
        """
        更新索引中的记忆条目。

        Args:
            memory_id: 记忆 ID
            entry: 记忆条目信息
        """
        # 更新 entries
        self._index["entries"][memory_id] = entry

        # 更新 by_topic 索引
        topic = entry.get("topic", "general")
        if topic not in self._index["by_topic"]:
            self._index["by_topic"][topic] = []
        if memory_id not in self._index["by_topic"][topic]:
            self._index["by_topic"][topic].append(memory_id)

        # 更新 by_time 索引（按日期分组）
        date_str = datetime.fromtimestamp(entry["timestamp"]).strftime("%Y-%m-%d")
        if date_str not in self._index["by_time"]:
            self._index["by_time"][date_str] = []
        if memory_id not in self._index["by_time"][date_str]:
            self._index["by_time"][date_str].append(memory_id)

        # 更新 by_importance 索引（按重要性级别分组）
        importance_level = self._importance_level(entry.get("importance", 0.5))
        if importance_level not in self._index["by_importance"]:
            self._index["by_importance"][importance_level] = []
        if memory_id not in self._index["by_importance"][importance_level]:
            self._index["by_importance"][importance_level].append(memory_id)

        self._save_index()

    @staticmethod
    def _importance_level(importance: float) -> str:
        """将重要性数值转为级别标签"""
        if importance >= 0.8:
            return "critical"
        elif importance >= 0.6:
            return "high"
        elif importance >= 0.4:
            return "medium"
        else:
            return "low"

    # ── 记忆存储 ──

    def store(
        self,
        content: str,
        topic: str = "general",
        importance: float = 0.5,
        tags: list[str] = None,
        metadata: dict = None,
    ) -> str:
        """
        存储一条长期记忆。

        Args:
            content: 记忆内容
            topic: 主题分类
            importance: 重要性评分 [0, 1]
            tags: 标签列表
            metadata: 附加元数据

        Returns:
            记忆 ID
        """
        memory_id = f"mem_{int(time.time())}_{uuid.uuid4().hex[:6]}"
        timestamp = time.time()

        # 构建记忆数据
        memory_data = {
            "id": memory_id,
            "content": content,
            "topic": topic,
            "importance": max(0.0, min(1.0, importance)),
            "tags": tags or [],
            "metadata": metadata or {},
            "timestamp": timestamp,
            "created_at": datetime.fromtimestamp(timestamp).isoformat(),
            "access_count": 0,
            "last_accessed": timestamp,
        }

        # 保存记忆文件
        memory_file = self._memories_dir / f"{memory_id}.json"
        with open(memory_file, "w", encoding="utf-8") as f:
            json.dump(memory_data, f, ensure_ascii=False, indent=2)

        # 更新索引
        index_entry = {
            "summary": content[:100],
            "topic": topic,
            "importance": importance,
            "timestamp": timestamp,
            "tags": tags or [],
        }
        self._update_index(memory_id, index_entry)

        return memory_id

    def retrieve(self, memory_id: str) -> Optional[dict]:
        """
        检索指定 ID 的记忆。

        Args:
            memory_id: 记忆 ID

        Returns:
            记忆数据字典，不存在则返回 None
        """
        memory_file = self._memories_dir / f"{memory_id}.json"
        if not memory_file.exists():
            return None

        with open(memory_file, "r", encoding="utf-8") as f:
            data = json.load(f)

        # 更新访问计数和最后访问时间
        data["access_count"] = data.get("access_count", 0) + 1
        data["last_accessed"] = time.time()
        with open(memory_file, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

        return data

    # ── 记忆检索 ──

    def search_by_keyword(self, keyword: str, limit: int = 10) -> list[dict]:
        """
        按关键词检索记忆。
        在记忆内容和标签中搜索匹配项。

        Args:
            keyword: 搜索关键词
            limit: 返回结果上限

        Returns:
            匹配的记忆列表
        """
        keyword_lower = keyword.lower()
        results = []

        for memory_id, entry in self._index["entries"].items():
            # 在摘要中搜索
            if keyword_lower in entry.get("summary", "").lower():
                data = self.retrieve(memory_id)
                if data:
                    results.append(data)
                continue
            # 在标签中搜索
            if any(keyword_lower in tag.lower() for tag in entry.get("tags", [])):
                data = self.retrieve(memory_id)
                if data:
                    results.append(data)

            if len(results) >= limit:
                break

        return results

    def search_by_time_range(
        self,
        start_time: Optional[float] = None,
        end_time: Optional[float] = None,
        limit: int = 10,
    ) -> list[dict]:
        """
        按时间范围检索记忆。

        Args:
            start_time: 起始时间戳（含），None 则不限
            end_time: 结束时间戳（含），None 则不限
            limit: 返回结果上限

        Returns:
            匹配的记忆列表（按时间降序）
        """
        results = []
        for memory_id, entry in self._index["entries"].items():
            ts = entry.get("timestamp", 0)
            if start_time is not None and ts < start_time:
                continue
            if end_time is not None and ts > end_time:
                continue
            data = self.retrieve(memory_id)
            if data:
                results.append(data)

        # 按时间降序排列
        results.sort(key=lambda x: x["timestamp"], reverse=True)
        return results[:limit]

    def search_by_topic(self, topic: str, limit: int = 10) -> list[dict]:
        """
        按主题检索记忆。

        Args:
            topic: 主题名称
            limit: 返回结果上限

        Returns:
            匹配的记忆列表
        """
        memory_ids = self._index["by_topic"].get(topic, [])
        results = []
        for memory_id in memory_ids[:limit]:
            data = self.retrieve(memory_id)
            if data:
                results.append(data)
        return results

    def search(
        self,
        keyword: Optional[str] = None,
        topic: Optional[str] = None,
        start_time: Optional[float] = None,
        end_time: Optional[float] = None,
        min_importance: Optional[float] = None,
        limit: int = 10,
    ) -> list[dict]:
        """
        组合条件检索记忆。

        Args:
            keyword: 关键词过滤
            topic: 主题过滤
            start_time: 起始时间戳
            end_time: 结束时间戳
            min_importance: 最低重要性
            limit: 返回结果上限

        Returns:
            匹配的记忆列表
        """
        candidates = set(self._index["entries"].keys())

        # 按主题过滤
        if topic is not None:
            topic_ids = set(self._index["by_topic"].get(topic, []))
            candidates &= topic_ids

        # 按时间范围过滤
        if start_time is not None or end_time is not None:
            time_ids = set()
            for memory_id, entry in self._index["entries"].items():
                ts = entry.get("timestamp", 0)
                if start_time is not None and ts < start_time:
                    continue
                if end_time is not None and ts > end_time:
                    continue
                time_ids.add(memory_id)
            candidates &= time_ids

        # 按重要性过滤
        if min_importance is not None:
            importance_ids = set()
            for memory_id, entry in self._index["entries"].items():
                if entry.get("importance", 0) >= min_importance:
                    importance_ids.add(memory_id)
            candidates &= importance_ids

        # 按关键词过滤
        if keyword is not None:
            keyword_lower = keyword.lower()
            keyword_ids = set()
            for memory_id, entry in self._index["entries"].items():
                if keyword_lower in entry.get("summary", "").lower():
                    keyword_ids.add(memory_id)
                    continue
                if any(keyword_lower in tag.lower() for tag in entry.get("tags", [])):
                    keyword_ids.add(memory_id)
            candidates &= keyword_ids

        # 加载记忆数据并排序
        results = []
        for memory_id in candidates:
            data = self.retrieve(memory_id)
            if data:
                results.append(data)

        results.sort(key=lambda x: x["timestamp"], reverse=True)
        return results[:limit]

    # ── 记忆合并与压缩 ──

    def merge_memories(self, memory_ids: list[str], new_topic: str = None) -> Optional[str]:
        """
        合并多条记忆为一条新记忆。
        将指定记忆的内容合并，生成新的记忆条目，原记忆标记为已合并。

        Args:
            memory_ids: 要合并的记忆 ID 列表
            new_topic: 合并后的主题，None 则使用第一条记忆的主题

        Returns:
            新记忆的 ID，失败返回 None
        """
        if len(memory_ids) < 2:
            return None

        memories = []
        for mid in memory_ids:
            data = self.retrieve(mid)
            if data:
                memories.append(data)

        if len(memories) < 2:
            return None

        # 合并内容
        merged_parts = []
        for mem in sorted(memories, key=lambda x: x["timestamp"]):
            merged_parts.append(f"[{mem['created_at']}] {mem['content']}")

        merged_content = "\n---\n".join(merged_parts)

        # 合并标签
        merged_tags = list(set(
            tag for mem in memories for tag in mem.get("tags", [])
        ))

        # 取最高重要性
        max_importance = max(mem.get("importance", 0.5) for mem in memories)

        # 确定主题
        topic = new_topic or memories[0].get("topic", "general")

        # 存储合并后的新记忆
        new_id = self.store(
            content=merged_content,
            topic=topic,
            importance=max_importance,
            tags=merged_tags,
            metadata={"merged_from": memory_ids, "merge_type": "consolidation"},
        )

        # 删除原记忆
        for mid in memory_ids:
            self.delete(mid)

        return new_id

    def compress_topic(self, topic: str, max_entries: int = 5) -> int:
        """
        压缩指定主题的记忆。
        当某主题下记忆超过 max_entries 时，将最早的记忆合并压缩。

        Args:
            topic: 主题名称
            max_entries: 该主题保留的最大记忆数

        Returns:
            压缩后减少的记忆数量
        """
        topic_ids = self._index["by_topic"].get(topic, [])
        if len(topic_ids) <= max_entries:
            return 0

        # 按时间排序，最早的排在前面
        sorted_ids = sorted(
            topic_ids,
            key=lambda mid: self._index["entries"].get(mid, {}).get("timestamp", 0),
        )

        # 需要压缩的数量
        excess = len(sorted_ids) - max_entries + 1  # +1 因为合并后会产生一条新记忆
        ids_to_merge = sorted_ids[:excess]

        new_id = self.merge_memories(ids_to_merge, new_topic=topic)
        if new_id:
            return excess - 1  # 合并后净减少的数量

        return 0

    # ── 记忆删除 ──

    def delete(self, memory_id: str) -> bool:
        """
        删除指定记忆。

        Args:
            memory_id: 记忆 ID

        Returns:
            是否删除成功
        """
        # 删除记忆文件
        memory_file = self._memories_dir / f"{memory_id}.json"
        if not memory_file.exists():
            return False

        memory_file.unlink()

        # 从索引中移除
        entry = self._index["entries"].pop(memory_id, None)
        if entry:
            # 从 by_topic 移除
            topic = entry.get("topic", "general")
            if topic in self._index["by_topic"]:
                self._index["by_topic"][topic] = [
                    mid for mid in self._index["by_topic"][topic] if mid != memory_id
                ]
                if not self._index["by_topic"][topic]:
                    del self._index["by_topic"][topic]

            # 从 by_time 移除
            date_str = datetime.fromtimestamp(entry.get("timestamp", 0)).strftime("%Y-%m-%d")
            if date_str in self._index["by_time"]:
                self._index["by_time"][date_str] = [
                    mid for mid in self._index["by_time"][date_str] if mid != memory_id
                ]
                if not self._index["by_time"][date_str]:
                    del self._index["by_time"][date_str]

            # 从 by_importance 移除
            importance_level = self._importance_level(entry.get("importance", 0.5))
            if importance_level in self._index["by_importance"]:
                self._index["by_importance"][importance_level] = [
                    mid for mid in self._index["by_importance"][importance_level] if mid != memory_id
                ]
                if not self._index["by_importance"][importance_level]:
                    del self._index["by_importance"][importance_level]

        self._save_index()
        return True

    # ── 统计信息 ──

    @property
    def total_count(self) -> int:
        """记忆总数"""
        return len(self._index["entries"])

    @property
    def topics(self) -> list[str]:
        """所有主题列表"""
        return list(self._index["by_topic"].keys())

    def get_topic_counts(self) -> dict[str, int]:
        """获取各主题的记忆数量"""
        return {topic: len(ids) for topic, ids in self._index["by_topic"].items()}

    def clear(self) -> None:
        """清空所有长期记忆"""
        # 删除所有记忆文件
        for memory_file in self._memories_dir.glob("mem_*.json"):
            memory_file.unlink()

        # 重置索引
        self._index = {
            "by_topic": {},
            "by_time": {},
            "by_importance": {},
            "entries": {},
        }
        self._save_index()

    def __repr__(self) -> str:
        return f"LongTermMemory(total={self.total_count}, topics={len(self.topics)})"
