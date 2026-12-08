"""
向量存储模块。
封装 chromadb 向量数据库，提供文档嵌入、索引、相似度搜索和集合管理功能。
可独立于 RAGModule 使用。
"""

import hashlib
import math
from pathlib import Path
from typing import Optional

from utils.logger import get_trace_logger

try:
    import chromadb
    from chromadb.config import Settings as ChromaSettings
    from chromadb.api.types import Documents, EmbeddingFunction, Embeddings
    CHROMADB_AVAILABLE = True
except ImportError:
    CHROMADB_AVAILABLE = False


class SimpleHashEmbeddingFunction(EmbeddingFunction):
    """
    基于 hash 的简易 Embedding 函数，无需下载模型。
    生产环境应替换为 sentence-transformers 或 OpenAI Embedding。
    此实现使用确定性 hash 映射到固定维度向量，仅用于开发测试。
    逻辑从 memory.rag.SimpleHashEmbeddingFunction 复制而来。
    """

    DIMENSION = 384

    def __init__(self):
        pass

    @classmethod
    def name(cls) -> str:
        return "simple_hash"

    def get_config(self) -> dict:
        return {"name": "simple_hash", "dimension": self.DIMENSION}

    @classmethod
    def build_from_config(cls, config: dict) -> "SimpleHashEmbeddingFunction":
        return cls()

    def __call__(self, input: Documents) -> Embeddings:
        embeddings = []
        for text in input:
            vector = []
            for i in range(self.DIMENSION):
                seed = f"{text}__{i}"
                h = int(hashlib.sha256(seed.encode("utf-8")).hexdigest(), 16)
                val = (h % 10000) / 10000.0
                val = math.sin(val * 2 * math.pi + i * 0.1)
                vector.append(val)
            embeddings.append(vector)
        return embeddings


class VectorStore:
    """
    向量存储管理器。
    封装 chromadb，提供：
    - 文档嵌入与索引
    - 相似度搜索
    - 集合管理（创建/删除/清空）
    - 可独立于 RAGModule 使用
    """

    def __init__(
        self,
        persist_directory: str = None,
        collection_name: str = "default_collection",
        embedding_function: Optional[EmbeddingFunction] = None,
    ):
        """
        初始化向量存储。

        Args:
            persist_directory: 持久化目录路径
            collection_name: 集合名称
            embedding_function: 自定义嵌入函数，None 则使用 SimpleHashEmbeddingFunction

        Raises:
            ImportError: chromadb 未安装
        """
        if not CHROMADB_AVAILABLE:
            raise ImportError(
                "chromadb 未安装！请运行: pip install chromadb"
            )

        if persist_directory is None:
            persist_directory = str(
                Path(__file__).resolve().parent.parent.parent / "data" / "vector_store"
            )

        self.persist_directory = persist_directory
        self.collection_name = collection_name

        # 初始化 chromadb 客户端
        self.client = chromadb.PersistentClient(
            path=persist_directory,
            settings=ChromaSettings(anonymized_telemetry=False),
        )

        # 设置嵌入函数
        self.embedding_function = embedding_function or SimpleHashEmbeddingFunction()

        # 获取或创建集合
        self.collection = self.client.get_or_create_collection(
            name=collection_name,
            embedding_function=self.embedding_function,
            metadata={"hnsw:space": "cosine"},
        )

    # ── 文档嵌入与索引 ──

    def add_documents(
        self,
        documents: list[str],
        ids: list[str] = None,
        metadatas: list[dict] = None,
    ) -> int:
        """
        添加文档到向量存储。

        Args:
            documents: 文档文本列表
            ids: 文档 ID 列表，None 则自动生成
            metadatas: 元数据列表

        Returns:
            添加的文档数量
        """
        if not documents:
            return 0

        if ids is None:
            # 基于内容 hash 生成 ID
            existing_count = self.collection.count()
            ids = [
                f"doc_{existing_count + i}_{hashlib.md5(doc.encode()).hexdigest()[:8]}"
                for i, doc in enumerate(documents)
            ]

        if metadatas is None:
            metadatas = [{}] * len(documents)

        self.collection.add(
            ids=ids,
            documents=documents,
            metadatas=metadatas,
        )

        return len(documents)

    def add_document(self, document: str, doc_id: str = None, metadata: dict = None) -> str:
        """
        添加单个文档。

        Args:
            document: 文档文本
            doc_id: 文档 ID，None 则自动生成
            metadata: 元数据

        Returns:
            文档 ID
        """
        if doc_id is None:
            existing_count = self.collection.count()
            doc_id = f"doc_{existing_count}_{hashlib.md5(document.encode()).hexdigest()[:8]}"

        self.collection.add(
            ids=[doc_id],
            documents=[document],
            metadatas=[metadata or {}],
        )

        return doc_id

    def update_document(self, doc_id: str, document: str, metadata: dict = None) -> None:
        """
        更新已有文档。

        Args:
            doc_id: 文档 ID
            document: 新文档文本
            metadata: 新元数据
        """
        self.collection.update(
            ids=[doc_id],
            documents=[document],
            metadatas=[metadata or {}],
        )

    # ── 相似度搜索 ──

    def search(
        self,
        query: str,
        top_k: int = 5,
        where: Optional[dict] = None,
    ) -> list[dict]:
        """
        基于查询文本进行相似度搜索。

        Args:
            query: 查询文本
            top_k: 返回最相似的 K 个结果
            where: 元数据过滤条件（chromadb where 子句）

        Returns:
            搜索结果列表，每项包含 {"id": str, "content": str, "metadata": dict, "distance": float}
        """
        if self.collection.count() == 0:
            return []

        logger = get_trace_logger()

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
                doc_id = results["ids"][0][i] if results["ids"] else ""
                retrieved.append({
                    "id": doc_id,
                    "content": doc,
                    "metadata": metadata,
                    "distance": distance,
                })

        logger.rag_retrieval(
            query=query, results_count=len(retrieved), duration_ms=0
        )

        return retrieved

    def search_by_embedding(
        self,
        embedding: list[float],
        top_k: int = 5,
        where: Optional[dict] = None,
    ) -> list[dict]:
        """
        基于嵌入向量进行相似度搜索。

        Args:
            embedding: 查询嵌入向量
            top_k: 返回最相似的 K 个结果
            where: 元数据过滤条件

        Returns:
            搜索结果列表
        """
        if self.collection.count() == 0:
            return []

        query_params = {
            "query_embeddings": [embedding],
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
                doc_id = results["ids"][0][i] if results["ids"] else ""
                retrieved.append({
                    "id": doc_id,
                    "content": doc,
                    "metadata": metadata,
                    "distance": distance,
                })

        return retrieved

    # ── 集合管理 ──

    def create_collection(self, name: str, metadata: dict = None) -> None:
        """
        创建新集合。

        Args:
            name: 集合名称
            metadata: 集合元数据
        """
        self.client.get_or_create_collection(
            name=name,
            embedding_function=self.embedding_function,
            metadata=metadata or {"hnsw:space": "cosine"},
        )

    def delete_collection(self, name: str = None) -> None:
        """
        删除集合。

        Args:
            name: 集合名称，None 则删除当前集合
        """
        target_name = name or self.collection_name
        self.client.delete_collection(target_name)

        # 如果删除的是当前集合，则重新创建空集合
        if target_name == self.collection_name:
            self.collection = self.client.get_or_create_collection(
                name=self.collection_name,
                embedding_function=self.embedding_function,
                metadata={"hnsw:space": "cosine"},
            )

    def clear_collection(self) -> None:
        """清空当前集合中的所有文档"""
        self.delete_collection(self.collection_name)

    def list_collections(self) -> list[str]:
        """
        列出所有集合名称。

        Returns:
            集合名称列表
        """
        return [col.name for col in self.client.list_collections()]

    def switch_collection(self, name: str) -> None:
        """
        切换到指定集合。

        Args:
            name: 集合名称
        """
        self.collection_name = name
        self.collection = self.client.get_or_create_collection(
            name=name,
            embedding_function=self.embedding_function,
            metadata={"hnsw:space": "cosine"},
        )

    # ── 文档管理 ──

    def delete_documents(self, ids: list[str]) -> None:
        """
        删除指定 ID 的文档。

        Args:
            ids: 要删除的文档 ID 列表
        """
        self.collection.delete(ids=ids)

    def get_document(self, doc_id: str) -> Optional[dict]:
        """
        获取指定 ID 的文档。

        Args:
            doc_id: 文档 ID

        Returns:
            文档信息，不存在则返回 None
        """
        results = self.collection.get(ids=[doc_id])
        if not results["ids"]:
            return None

        return {
            "id": results["ids"][0],
            "content": results["documents"][0] if results["documents"] else "",
            "metadata": results["metadatas"][0] if results["metadatas"] else {},
        }

    def get_all_documents(self) -> list[dict]:
        """
        获取当前集合中的所有文档。

        Returns:
            文档列表
        """
        results = self.collection.get()
        documents = []
        if results["ids"]:
            for i, doc_id in enumerate(results["ids"]):
                documents.append({
                    "id": doc_id,
                    "content": results["documents"][i] if results["documents"] else "",
                    "metadata": results["metadatas"][i] if results["metadatas"] else {},
                })
        return documents

    # ── 统计信息 ──

    @property
    def document_count(self) -> int:
        """当前集合中的文档数量"""
        return self.collection.count()

    def __repr__(self) -> str:
        return f"VectorStore(collection={self.collection_name}, documents={self.document_count})"
