"""
RAG 模块核心。
整合 indexing + retrieval + chunking，保持与原 memory.rag.RAGModule 兼容的接口。
"""

from pathlib import Path
from typing import Optional

from memory.rag.indexing import IndexingModule
from memory.rag.retrieval import RetrievalModule
from memory.rag.chunking import ChunkingModule

try:
    import chromadb
    from chromadb.config import Settings as ChromaSettings
    CHROMADB_AVAILABLE = True
except ImportError:
    CHROMADB_AVAILABLE = False

# 复用 vector_store 中的 SimpleHashEmbeddingFunction
from memory.vector_store.vector_store import SimpleHashEmbeddingFunction


class RAGModule:
    """
    RAG 模块：整合文档加载、切片、向量化存储与检索。
    基于 chromadb 实现向量存储和相似度搜索。

    保持与原 memory.rag.RAGModule 完全兼容的接口，
    内部委托给 IndexingModule、RetrievalModule、ChunkingModule。
    """

    def __init__(
        self,
        persist_directory: str = None,
        collection_name: str = "knowledge_base",
        chunk_size: int = 500,
        chunk_overlap: int = 100,
    ):
        """
        初始化 RAG 模块。

        Args:
            persist_directory: chromadb 持久化目录
            collection_name: 集合名称
            chunk_size: 切片大小
            chunk_overlap: 切片重叠大小

        Raises:
            ImportError: chromadb 未安装
        """
        if not CHROMADB_AVAILABLE:
            raise ImportError(
                "chromadb 未安装！请运行: pip install chromadb"
            )

        if persist_directory is None:
            persist_directory = str(
                Path(__file__).resolve().parent.parent.parent / "data" / "chroma_db"
            )

        self.persist_directory = persist_directory
        self.collection_name = collection_name

        # 初始化子模块
        self.indexing = IndexingModule(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
        )
        self.chunker = ChunkingModule(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
        )
        self.retrieval = RetrievalModule()

        # 初始化 chromadb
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

        # 将 collection 注入到 retrieval 模块
        self.retrieval.set_collection(self.collection)

        # 兼容原接口：保留 loader 属性
        self.loader = self.indexing

    def add_document(self, filepath: str) -> int:
        """
        加载并索引单个文档。

        Args:
            filepath: 文件路径

        Returns:
            添加的文本块数量
        """
        chunks = self.indexing.index_file(filepath)
        return self._add_chunks(chunks)

    def add_directory(self, dirpath: str) -> int:
        """
        加载并索引目录下所有文档。

        Args:
            dirpath: 目录路径

        Returns:
            添加的文本块总数
        """
        chunks = self.indexing.index_directory(dirpath)
        return self._add_chunks(chunks)

    def add_text(self, text: str, metadata: dict = None) -> int:
        """
        直接添加文本内容到知识库。

        Args:
            text: 文本内容
            metadata: 附加元数据

        Returns:
            添加的文本块数量
        """
        chunks = self.indexing.index_text(text, metadata=metadata or {})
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
        return self.retrieval.retrieve(query, top_k=top_k)

    def get_context_for_query(self, query: str, top_k: int = 3) -> str:
        """
        根据查询获取格式化的上下文文本，用于注入 Prompt。

        Args:
            query: 查询文本
            top_k: 返回最相关的 K 个结果

        Returns:
            格式化的上下文字符串
        """
        return self.retrieval.get_context_for_query(query, top_k=top_k)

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
        self.retrieval.set_collection(self.collection)

    def __repr__(self) -> str:
        return f"RAGModule(collection={self.collection_name}, chunks={self.document_count})"
