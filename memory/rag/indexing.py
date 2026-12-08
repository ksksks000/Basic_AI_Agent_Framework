"""
文档索引模块。
负责文档加载和索引构建，从 memory.rag 提取 DocumentLoader 逻辑并扩展。
"""

from pathlib import Path
from typing import Optional

from memory.rag.chunking import ChunkingModule


class IndexingModule:
    """
    文档索引模块。
    负责：
    - 文档加载（支持 .txt / .md 文件和目录）
    - 文档切片（委托给 ChunkingModule）
    - 索引构建（将切片结果组织为可索引的结构）
    """

    SUPPORTED_EXTENSIONS = {".txt", ".md"}

    def __init__(
        self,
        chunk_size: int = 500,
        chunk_overlap: int = 100,
        separator: str = "\n\n",
    ):
        """
        初始化索引模块。

        Args:
            chunk_size: 切片大小（字符数）
            chunk_overlap: 切片重叠字符数
            separator: 段落分隔符
        """
        self.chunker = ChunkingModule(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            separator=separator,
        )

    # ── 文档加载 ──

    def load_file(self, filepath: str) -> dict:
        """
        加载单个文件。

        Args:
            filepath: 文件路径

        Returns:
            {"content": str, "metadata": {"filename": str, "filepath": str}}

        Raises:
            FileNotFoundError: 文件不存在
            ValueError: 不支持的文件类型
        """
        filepath = Path(filepath)
        if not filepath.exists():
            raise FileNotFoundError(f"文件不存在: {filepath}")
        if filepath.suffix.lower() not in self.SUPPORTED_EXTENSIONS:
            raise ValueError(
                f"不支持的文件类型: {filepath.suffix}，支持: {self.SUPPORTED_EXTENSIONS}"
            )

        with open(filepath, "r", encoding="utf-8") as f:
            content = f.read()

        return {
            "content": content,
            "metadata": {
                "filename": filepath.name,
                "filepath": str(filepath),
            },
        }

    def load_directory(self, dirpath: str) -> list[dict]:
        """
        递归加载目录下所有支持的文档。

        Args:
            dirpath: 目录路径

        Returns:
            文档列表

        Raises:
            FileNotFoundError: 目录不存在
        """
        dirpath = Path(dirpath)
        if not dirpath.exists():
            raise FileNotFoundError(f"目录不存在: {dirpath}")

        documents = []
        for filepath in sorted(dirpath.rglob("*")):
            if filepath.suffix.lower() in self.SUPPORTED_EXTENSIONS:
                try:
                    doc = self.load_file(filepath)
                    documents.append(doc)
                except Exception:
                    continue

        return documents

    def load_text(self, text: str, metadata: dict = None) -> dict:
        """
        加载纯文本内容。

        Args:
            text: 文本内容
            metadata: 附加元数据

        Returns:
            {"content": str, "metadata": dict}
        """
        return {
            "content": text,
            "metadata": metadata or {},
        }

    # ── 索引构建 ──

    def index_file(self, filepath: str) -> list[dict]:
        """
        加载文件并构建索引（切片）。

        Args:
            filepath: 文件路径

        Returns:
            切片列表
        """
        doc = self.load_file(filepath)
        return self.chunker.chunk(doc["content"], metadata=doc["metadata"])

    def index_directory(self, dirpath: str) -> list[dict]:
        """
        加载目录下所有文档并构建索引。

        Args:
            dirpath: 目录路径

        Returns:
            所有文档的切片列表
        """
        documents = self.load_directory(dirpath)
        all_chunks = []
        for doc in documents:
            chunks = self.chunker.chunk(doc["content"], metadata=doc["metadata"])
            all_chunks.extend(chunks)
        return all_chunks

    def index_text(self, text: str, metadata: dict = None) -> list[dict]:
        """
        对纯文本构建索引。

        Args:
            text: 文本内容
            metadata: 附加元数据

        Returns:
            切片列表
        """
        return self.chunker.chunk(text, metadata=metadata or {})

    def __repr__(self) -> str:
        return f"IndexingModule(chunker={self.chunker})"
