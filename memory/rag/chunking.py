"""
文本切片模块。
负责文本切片策略，从 memory.rag 提取 TextChunker 逻辑并扩展。
支持多种切片策略：固定大小、按段落、按句子。
"""

from typing import Optional
import re


class ChunkingModule:
    """
    文本切片模块。
    负责：
    - 固定大小切片（带重叠）
    - 按段落切片（保持语义完整性）
    - 按句子切片（细粒度控制）
    - 自适应切片（根据文本结构自动选择策略）
    """

    # 切片策略枚举
    STRATEGY_FIXED = "fixed"
    STRATEGY_PARAGRAPH = "paragraph"
    STRATEGY_SENTENCE = "sentence"
    STRATEGY_AUTO = "auto"

    def __init__(
        self,
        chunk_size: int = 500,
        chunk_overlap: int = 100,
        separator: str = "\n\n",
        strategy: str = "paragraph",
    ):
        """
        初始化切片模块。

        Args:
            chunk_size: 切片大小（字符数）
            chunk_overlap: 切片重叠字符数
            separator: 段落分隔符
            strategy: 切片策略（fixed/paragraph/sentence/auto）
        """
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self.separator = separator
        self.strategy = strategy

    def chunk(self, text: str, metadata: dict = None) -> list[dict]:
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

        if self.strategy == self.STRATEGY_FIXED:
            return self._chunk_fixed(text, metadata)
        elif self.strategy == self.STRATEGY_SENTENCE:
            return self._chunk_by_sentence(text, metadata)
        elif self.strategy == self.STRATEGY_AUTO:
            return self._chunk_auto(text, metadata)
        else:
            # 默认使用段落策略
            return self._chunk_by_paragraph(text, metadata)

    def _chunk_by_paragraph(self, text: str, metadata: dict = None) -> list[dict]:
        """
        按段落优先切分，保持语义完整性。
        与原 TextChunker.chunk_text 逻辑一致。

        Args:
            text: 原始文本
            metadata: 附加元数据

        Returns:
            切片列表
        """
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

    def _chunk_fixed(self, text: str, metadata: dict = None) -> list[dict]:
        """
        固定大小切片，按 chunk_size 切分，支持重叠。

        Args:
            text: 原始文本
            metadata: 附加元数据

        Returns:
            切片列表
        """
        chunks = []
        start = 0

        while start < len(text):
            end = start + self.chunk_size
            chunk_text = text[start:end].strip()

            if chunk_text:
                chunks.append({"content": chunk_text, "metadata": metadata or {}})

            # 移动到下一个位置（考虑重叠）
            start += self.chunk_size - self.chunk_overlap

            # 防止无限循环
            if self.chunk_overlap >= self.chunk_size:
                start = end

        return chunks

    def _chunk_by_sentence(self, text: str, metadata: dict = None) -> list[dict]:
        """
        按句子切分，将句子组合到接近 chunk_size 的块中。

        Args:
            text: 原始文本
            metadata: 附加元数据

        Returns:
            切片列表
        """
        # 中文和英文句子分割
        sentences = re.split(r'(?<=[。！？.!?])\s*', text)
        sentences = [s.strip() for s in sentences if s.strip()]

        if not sentences:
            return []

        chunks = []
        current_chunk = ""

        for sentence in sentences:
            if len(current_chunk) + len(sentence) > self.chunk_size and current_chunk:
                chunks.append({"content": current_chunk.strip(), "metadata": metadata or {}})

                # 重叠：保留最后几个句子
                if self.chunk_overlap > 0:
                    overlap_text = current_chunk[-self.chunk_overlap:]
                    current_chunk = overlap_text + sentence
                else:
                    current_chunk = sentence
            else:
                current_chunk += sentence

        if current_chunk.strip():
            chunks.append({"content": current_chunk.strip(), "metadata": metadata or {}})

        return chunks

    def _chunk_auto(self, text: str, metadata: dict = None) -> list[dict]:
        """
        自适应切片策略，根据文本特征选择最佳切片方式。

        策略选择逻辑：
        - 文本包含多个段落分隔符 → 段落策略
        - 文本主要是长句子 → 句子策略
        - 其他 → 固定大小策略

        Args:
            text: 原始文本
            metadata: 附加元数据

        Returns:
            切片列表
        """
        # 统计段落分隔符出现次数
        paragraph_count = text.count(self.separator)

        # 统计句子结束符出现次数
        sentence_count = len(re.findall(r'[。！？.!?]', text))

        # 根据文本特征选择策略
        if paragraph_count >= 3:
            return self._chunk_by_paragraph(text, metadata)
        elif sentence_count >= 5:
            return self._chunk_by_sentence(text, metadata)
        else:
            return self._chunk_fixed(text, metadata)

    def __repr__(self) -> str:
        return (
            f"ChunkingModule(size={self.chunk_size}, "
            f"overlap={self.chunk_overlap}, strategy={self.strategy})"
        )
