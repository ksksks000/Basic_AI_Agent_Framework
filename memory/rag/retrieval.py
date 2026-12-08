"""
检索模块。
负责向量检索和上下文格式化，从 memory.rag 提取 retrieve/get_context_for_query 逻辑。
"""

import time
from typing import Optional

from utils.logger import get_trace_logger

try:
    import chromadb
    from chromadb.api.types import EmbeddingFunction
    CHROMADB_AVAILABLE = True
except ImportError:
    CHROMADB_AVAILABLE = False


class RetrievalModule:
    """
    检索模块。
    负责：
    - 向量相似度检索
    - 上下文格式化（将检索结果格式化为可注入 Prompt 的文本）
    - 检索结果后处理（去重、排序、过滤）
    """

    def __init__(self, collection=None):
        """
        初始化检索模块。

        Args:
            collection: chromadb Collection 实例
        """
        self.collection = collection

    def set_collection(self, collection) -> None:
        """
        设置 chromadb Collection 实例。

        Args:
            collection: chromadb Collection
        """
        self.collection = collection

    def retrieve(
        self,
        query: str,
        top_k: int = 3,
        where: Optional[dict] = None,
    ) -> list[dict]:
        """
        根据查询文本检索最相关的文档片段。

        Args:
            query: 查询文本
            top_k: 返回最相关的 K 个结果
            where: 元数据过滤条件

        Returns:
            检索结果列表，每项包含 {"content": str, "metadata": dict, "distance": float}
        """
        if self.collection is None or self.collection.count() == 0:
            return []

        logger = get_trace_logger()
        rag_start = time.time()

        query_params = {
            "query_texts": [query],
            "n_results": min(top_k, self.collection.count()),
        }
        if where is not None:
            query_params["where"] = where

        results = self.collection.query(**query_params)

        retrieved = []
        if results and results["documents"]:
            for i, doc in enumerate(results["documents"][0]):
                distance = results["distances"][0][i] if results["distances"] else 0.0
                metadata = results["metadatas"][0][i] if results["metadatas"] else {}
                retrieved.append({
                    "content": doc,
                    "metadata": metadata,
                    "distance": distance,
                })

        rag_duration = (time.time() - rag_start) * 1000
        logger.rag_retrieval(
            query=query, results_count=len(retrieved), duration_ms=rag_duration
        )

        return retrieved

    def get_context_for_query(
        self,
        query: str,
        top_k: int = 3,
        where: Optional[dict] = None,
        max_distance: Optional[float] = None,
    ) -> str:
        """
        根据查询获取格式化的上下文文本，用于注入 Prompt。

        Args:
            query: 查询文本
            top_k: 返回最相关的 K 个结果
            where: 元数据过滤条件
            max_distance: 最大距离阈值，超过此值的结果被过滤

        Returns:
            格式化的上下文字符串
        """
        results = self.retrieve(query, top_k=top_k, where=where)

        if not results:
            return ""

        # 可选的距离过滤
        if max_distance is not None:
            results = [r for r in results if r["distance"] <= max_distance]

        # 去重（基于内容相似度）
        results = self._deduplicate(results)

        # 格式化上下文
        context_parts = []
        for i, result in enumerate(results, 1):
            source = result["metadata"].get("filename", "unknown")
            context_parts.append(f"[文档{i} - 来源: {source}]\n{result['content']}")

        return "\n\n".join(context_parts)

    def _deduplicate(self, results: list[dict], similarity_threshold: float = 0.95) -> list[dict]:
        """
        去除内容高度相似的检索结果。

        Args:
            results: 检索结果列表
            similarity_threshold: 相似度阈值

        Returns:
            去重后的结果列表
        """
        if len(results) <= 1:
            return results

        deduplicated = [results[0]]
        for result in results[1:]:
            is_duplicate = False
            for existing in deduplicated:
                # 简单的文本相似度检查：Jaccard 相似度
                similarity = self._jaccard_similarity(
                    result["content"], existing["content"]
                )
                if similarity > similarity_threshold:
                    is_duplicate = True
                    break
            if not is_duplicate:
                deduplicated.append(result)

        return deduplicated

    @staticmethod
    def _jaccard_similarity(text1: str, text2: str) -> float:
        """
        计算两个文本的 Jaccard 相似度（基于字符级 n-gram）。

        Args:
            text1: 文本1
            text2: 文本2

        Returns:
            相似度 [0, 1]
        """
        if not text1 or not text2:
            return 0.0

        # 使用字符级 3-gram
        n = 3
        set1 = set(text1[i:i+n] for i in range(len(text1) - n + 1))
        set2 = set(text2[i:i+n] for i in range(len(text2) - n + 1))

        if not set1 and not set2:
            return 1.0
        if not set1 or not set2:
            return 0.0

        intersection = len(set1 & set2)
        union = len(set1 | set2)
        return intersection / union if union > 0 else 0.0

    def __repr__(self) -> str:
        collection_name = self.collection.name if self.collection else "None"
        return f"RetrievalModule(collection={collection_name})"
