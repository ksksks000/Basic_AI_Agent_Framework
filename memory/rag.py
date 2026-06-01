"""
RAG（Retrieval-Augmented Generation）模块。
实现完整的 RAG 流水线：文档加载 → 文本切片 → 向量化存储 → 相似度检索。
基于 chromadb 作为向量数据库，使用其内置的 embedding 功能。
"""

import os
import time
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
        import hashlib
        import math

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


class TextChunker:
    """
    文本切片器，将长文档按固定大小切分为重叠的文本块。
    支持按段落优先切分，保持语义完整性。
    """

    def __init__(
        self,
        chunk_size: int = 500,
        chunk_overlap: int = 100,
        separator: str = "\n\n",
    ):
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self.separator = separator

    def chunk_text(self, text: str, metadata: dict = None) -> list[dict]:
        """
        将文本切分为多个块。

        Args:
            text: 原始文本
            metadata: 附加到每个块的元数据

        Returns:
            切片列表，每项包含 {"content": str, "metadata": dict}
        """
        if not text.strip():
            return []

        paragraphs = text.split(self.separator)
        chunks = []
        current_chunk = ""

        for para in paragraphs:
            if not para.strip():
                continue

            if len(current_chunk) + len(para) > self.chunk_size and current_chunk:
                chunk_data = {"content": current_chunk.strip(), "metadata": metadata or {}}
                chunks.append(chunk_data)

                if self.chunk_overlap > 0 and len(current_chunk) > self.chunk_overlap:
                    overlap_text = current_chunk[-self.chunk_overlap:]
                    current_chunk = overlap_text + self.separator + para
                else:
                    current_chunk = para
            else:
                if current_chunk:
                    current_chunk += self.separator + para
                else:
                    current_chunk = para

        if current_chunk.strip():
            chunk_data = {"content": current_chunk.strip(), "metadata": metadata or {}}
            chunks.append(chunk_data)

        return chunks


class DocumentLoader:
    """
    文档加载器，支持从文件和目录加载 .txt / .md 文档。
    """

    SUPPORTED_EXTENSIONS = {".txt", ".md"}

    @staticmethod
    def load_file(filepath: str) -> dict:
        """
        加载单个文件。

        Returns:
            {"content": str, "metadata": {"filename": str, "filepath": str}}
        """
        filepath = Path(filepath)
        if not filepath.exists():
            raise FileNotFoundError(f"文件不存在: {filepath}")
        if filepath.suffix.lower() not in DocumentLoader.SUPPORTED_EXTENSIONS:
            raise ValueError(f"不支持的文件类型: {filepath.suffix}，支持: {DocumentLoader.SUPPORTED_EXTENSIONS}")

        with open(filepath, "r", encoding="utf-8") as f:
            content = f.read()

        return {
            "content": content,
            "metadata": {
                "filename": filepath.name,
                "filepath": str(filepath),
            },
        }

    @staticmethod
    def load_directory(dirpath: str) -> list[dict]:
        """
        递归加载目录下所有支持的文档。

        Returns:
            文档列表
        """
        dirpath = Path(dirpath)
        if not dirpath.exists():
            raise FileNotFoundError(f"目录不存在: {dirpath}")

        documents = []
        for filepath in sorted(dirpath.rglob("*")):
            if filepath.suffix.lower() in DocumentLoader.SUPPORTED_EXTENSIONS:
                try:
                    doc = DocumentLoader.load_file(filepath)
                    documents.append(doc)
                except Exception:
                    continue

        return documents


class RAGModule:
    """
    RAG 模块：整合文档加载、切片、向量化存储与检索。
    基于 chromadb 实现向量存储和相似度搜索。
    """

    def __init__(
        self,
        persist_directory: str = None,
        collection_name: str = "knowledge_base",
        chunk_size: int = 500,
        chunk_overlap: int = 100,
    ):
        if not CHROMADB_AVAILABLE:
            raise ImportError(
                "chromadb 未安装！请运行: pip install chromadb"
            )

        if persist_directory is None:
            persist_directory = str(
                Path(__file__).resolve().parent.parent / "data" / "chroma_db"
            )

        self.persist_directory = persist_directory
        self.collection_name = collection_name
        self.chunker = TextChunker(chunk_size=chunk_size, chunk_overlap=chunk_overlap)
        self.loader = DocumentLoader()

        self.client = chromadb.PersistentClient(
            path=persist_directory,
            settings=ChromaSettings(anonymized_telemetry=False),
        )
        self.embedding_function = SimpleHashEmbeddingFunction()
        self.collection = self.client.get_or_create_collection(
            name=collection_name,
            embedding_function=self.embedding_function,
            metadata={"hnsw:space": "cosine"},
        )

    def add_document(self, filepath: str) -> int:
        """
        加载并索引单个文档。

        Returns:
            添加的文本块数量
        """
        doc = self.loader.load_file(filepath)
        chunks = self.chunker.chunk_text(doc["content"], metadata=doc["metadata"])
        return self._add_chunks(chunks)

    def add_directory(self, dirpath: str) -> int:
        """
        加载并索引目录下所有文档。

        Returns:
            添加的文本块总数
        """
        documents = self.loader.load_directory(dirpath)
        total_chunks = 0
        for doc in documents:
            chunks = self.chunker.chunk_text(doc["content"], metadata=doc["metadata"])
            total_chunks += self._add_chunks(chunks)
        return total_chunks

    def add_text(self, text: str, metadata: dict = None) -> int:
        """
        直接添加文本内容到知识库。

        Returns:
            添加的文本块数量
        """
        chunks = self.chunker.chunk_text(text, metadata=metadata or {})
        return self._add_chunks(chunks)

    def _add_chunks(self, chunks: list[dict]) -> int:
        """
        将文本块添加到 chromadb 集合。
        自动生成唯一 ID，避免重复。
        """
        if not chunks:
            return 0

        ids = []
        documents = []
        metadatas = []

        for i, chunk in enumerate(chunks):
            chunk_id = f"{chunk['metadata'].get('filename', 'text')}_{len(self.collection.get()['ids']) + i}"
            ids.append(chunk_id)
            documents.append(chunk["content"])
            metadatas.append(chunk["metadata"])

        self.collection.add(
            ids=ids,
            documents=documents,
            metadatas=metadatas,
        )

        return len(chunks)

    def retrieve(self, query: str, top_k: int = 3) -> list[dict]:
        """
        根据查询文本检索最相关的文档片段。

        Args:
            query: 查询文本
            top_k: 返回最相关的 K 个结果

        Returns:
            检索结果列表，每项包含 {"content": str, "metadata": dict, "distance": float}
        """
        if self.collection.count() == 0:
            return []

        logger = get_trace_logger()
        rag_start = time.time()

        results = self.collection.query(
            query_texts=[query],
            n_results=min(top_k, self.collection.count()),
        )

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

    def get_context_for_query(self, query: str, top_k: int = 3) -> str:
        """
        根据查询获取格式化的上下文文本，用于注入 Prompt。

        Returns:
            格式化的上下文字符串
        """
        results = self.retrieve(query, top_k=top_k)

        if not results:
            return ""

        context_parts = []
        for i, result in enumerate(results, 1):
            source = result["metadata"].get("filename", "unknown")
            context_parts.append(f"[文档{i} - 来源: {source}]\n{result['content']}")

        return "\n\n".join(context_parts)

    @property
    def document_count(self) -> int:
        """知识库中的文档块数量"""
        return self.collection.count()

    def clear(self) -> None:
        """清空知识库"""
        self.client.delete_collection(self.collection_name)
        self.collection = self.client.get_or_create_collection(
            name=self.collection_name,
            embedding_function=self.embedding_function,
            metadata={"hnsw:space": "cosine"},
        )

    def __repr__(self) -> str:
        return f"RAGModule(collection={self.collection_name}, chunks={self.document_count})"
