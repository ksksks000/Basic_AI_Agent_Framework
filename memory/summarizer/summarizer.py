"""
摘要生成模块。
支持基于 LLM 或规则的对话摘要生成、多轮对话压缩、关键信息提取和摘要缓存。
"""

import json
import hashlib
import time
from pathlib import Path
from typing import Optional

from core.config import Config

try:
    from core.llm_client import LLMClient
    LLM_AVAILABLE = True
except ImportError:
    LLM_AVAILABLE = False


class Summarizer:
    """
    摘要生成器。
    支持：
    - 对话摘要生成（基于 LLM 或规则）
    - 多轮对话压缩
    - 关键信息提取
    - 摘要缓存（避免重复生成）
    """

    # 摘要生成的系统提示词
    SUMMARY_SYSTEM_PROMPT = (
        "你是一个专业的对话摘要助手。请根据给定的对话内容，生成简洁准确的摘要。"
        "摘要要求：\n"
        "1. 保留关键信息和重要细节\n"
        "2. 去除冗余和重复内容\n"
        "3. 保持客观中立的语气\n"
        "4. 摘要长度约为原文的 20%-30%\n"
        "5. 用中文输出"
    )

    KEY_INFO_SYSTEM_PROMPT = (
        "你是一个信息提取助手。请从给定的对话内容中提取关键信息。"
        "输出格式为 JSON 列表，每项包含：\n"
        '- "topic": 主题\n'
        '- "content": 关键内容\n'
        '- "importance": 重要性评分 (0-1)\n\n'
        "示例：\n"
        '[{"topic": "用户需求", "content": "用户需要实现一个RAG系统", "importance": 0.9}]'
    )

    def __init__(
        self,
        cache_dir: str = None,
        use_llm: bool = True,
        max_cache_size: int = 100,
    ):
        """
        初始化摘要生成器。

        Args:
            cache_dir: 摘要缓存目录，None 则使用默认路径
            use_llm: 是否使用 LLM 生成摘要，False 则使用规则方法
            max_cache_size: 缓存最大条目数
        """
        if cache_dir is None:
            cache_dir = str(
                Path(__file__).resolve().parent.parent.parent / "data" / "summary_cache"
            )
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.use_llm = use_llm
        self.max_cache_size = max_cache_size

        # LLM 客户端（延迟初始化）
        self._llm_client = None

        # 内存缓存
        self._memory_cache: dict[str, dict] = {}

    def _get_llm_client(self):
        """延迟初始化 LLM 客户端"""
        if self._llm_client is None and self.use_llm:
            if not LLM_AVAILABLE:
                self.use_llm = False
                return None
            try:
                config = Config()
                if config.is_configured:
                    self._llm_client = LLMClient(config)
                else:
                    self.use_llm = False
            except (ValueError, Exception):
                self.use_llm = False
        return self._llm_client

    # ── 摘要缓存 ──

    def _compute_cache_key(self, content: str) -> str:
        """根据内容计算缓存键"""
        return hashlib.sha256(content.encode("utf-8")).hexdigest()[:16]

    def _get_from_cache(self, cache_key: str) -> Optional[str]:
        """
        从缓存获取摘要。

        Args:
            cache_key: 缓存键

        Returns:
            缓存的摘要文本，不存在则返回 None
        """
        # 先查内存缓存
        if cache_key in self._memory_cache:
            return self._memory_cache[cache_key].get("summary")

        # 再查文件缓存
        cache_file = self.cache_dir / f"{cache_key}.json"
        if cache_file.exists():
            try:
                with open(cache_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                # 写入内存缓存
                self._memory_cache[cache_key] = data
                return data.get("summary")
            except (json.JSONDecodeError, IOError):
                pass

        return None

    def _save_to_cache(self, cache_key: str, summary: str, original_length: int) -> None:
        """
        保存摘要到缓存。

        Args:
            cache_key: 缓存键
            summary: 摘要文本
            original_length: 原文长度
        """
        data = {
            "summary": summary,
            "original_length": original_length,
            "timestamp": time.time(),
        }

        # 保存到内存缓存
        self._memory_cache[cache_key] = data

        # 检查缓存大小限制
        if len(self._memory_cache) > self.max_cache_size:
            # 移除最旧的一半缓存
            sorted_keys = sorted(
                self._memory_cache.keys(),
                key=lambda k: self._memory_cache[k].get("timestamp", 0),
            )
            for key in sorted_keys[: len(sorted_keys) // 2]:
                del self._memory_cache[key]

        # 保存到文件缓存
        cache_file = self.cache_dir / f"{cache_key}.json"
        try:
            with open(cache_file, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except IOError:
            pass

    # ── 对话摘要生成 ──

    def summarize_conversation(self, messages: list[dict], force_regenerate: bool = False) -> str:
        """
        生成对话摘要。

        Args:
            messages: 消息列表，格式为 [{"role": str, "content": str}, ...]
            force_regenerate: 是否强制重新生成（忽略缓存）

        Returns:
            对话摘要文本
        """
        if not messages:
            return ""

        # 将消息格式化为文本
        conversation_text = self._format_messages(messages)

        # 检查缓存
        cache_key = self._compute_cache_key(conversation_text)
        if not force_regenerate:
            cached = self._get_from_cache(cache_key)
            if cached is not None:
                return cached

        # 生成摘要
        if self.use_llm:
            summary = self._summarize_with_llm(conversation_text)
        else:
            summary = self._summarize_with_rules(conversation_text)

        # 保存缓存
        self._save_to_cache(cache_key, summary, len(conversation_text))

        return summary

    def _format_messages(self, messages: list[dict]) -> str:
        """将消息列表格式化为文本"""
        parts = []
        for msg in messages:
            role = msg.get("role", "unknown")
            content = msg.get("content", "")
            if role == "system":
                parts.append(f"[系统] {content}")
            elif role == "user":
                parts.append(f"[用户] {content}")
            elif role == "assistant":
                parts.append(f"[助手] {content}")
            else:
                parts.append(f"[{role}] {content}")
        return "\n".join(parts)

    def _summarize_with_llm(self, conversation_text: str) -> str:
        """
        使用 LLM 生成摘要。

        Args:
            conversation_text: 格式化后的对话文本

        Returns:
            摘要文本
        """
        client = self._get_llm_client()
        if client is None:
            return self._summarize_with_rules(conversation_text)

        try:
            messages = [
                {"role": "system", "content": self.SUMMARY_SYSTEM_PROMPT},
                {"role": "user", "content": f"请对以下对话内容生成摘要：\n\n{conversation_text}"},
            ]
            summary = client.chat(messages, temperature=0.3, max_tokens=512)
            return summary.strip()
        except Exception:
            # LLM 调用失败时回退到规则方法
            return self._summarize_with_rules(conversation_text)

    def _summarize_with_rules(self, conversation_text: str) -> str:
        """
        使用规则方法生成摘要（不依赖 LLM）。
        策略：提取每轮对话的关键句子，合并为摘要。

        Args:
            conversation_text: 格式化后的对话文本

        Returns:
            摘要文本
        """
        lines = conversation_text.split("\n")
        summary_parts = []

        for line in lines:
            if not line.strip():
                continue

            # 提取角色和内容
            if line.startswith("["):
                bracket_end = line.index("]") if "]" in line else -1
                if bracket_end > 0:
                    role = line[1:bracket_end]
                    content = line[bracket_end + 1:].strip()
                else:
                    role = ""
                    content = line
            else:
                role = ""
                content = line

            # 规则化压缩：取每条消息的前 N 个字符
            max_len = 80
            if len(content) > max_len:
                # 尝试在句号处截断
                truncated = content[:max_len]
                for sep in ["。", "！", "？", ".", "!", "?"]:
                    last_sep = truncated.rfind(sep)
                    if last_sep > max_len // 2:
                        truncated = truncated[: last_sep + 1]
                        break
                content = truncated + "..."
            summary_parts.append(f"[{role}] {content}" if role else content)

        return "\n".join(summary_parts)

    # ── 多轮对话压缩 ──

    def compress_conversation(
        self,
        messages: list[dict],
        keep_recent: int = 2,
    ) -> list[dict]:
        """
        压缩多轮对话，将早期消息摘要化，保留最近的消息。

        Args:
            messages: 原始消息列表
            keep_recent: 保留最近 N 轮（一轮 = 一条 user + 一条 assistant）不压缩

        Returns:
            压缩后的消息列表
        """
        if len(messages) <= keep_recent * 2 + 1:
            return messages

        # 分离系统消息
        system_messages = [m for m in messages if m["role"] == "system"]
        non_system_messages = [m for m in messages if m["role"] != "system"]

        # 计算保留的消息数量
        keep_count = keep_recent * 2  # user + assistant
        if keep_count >= len(non_system_messages):
            return messages

        # 需要压缩的早期消息
        to_compress = non_system_messages[:-keep_count]
        # 保留的最近消息
        recent_messages = non_system_messages[-keep_count:]

        # 生成早期消息的摘要
        summary = self.summarize_conversation(to_compress)

        # 构建压缩后的消息列表
        result = list(system_messages)
        if summary:
            result.append({
                "role": "system",
                "content": f"[对话历史摘要]\n{summary}",
            })
        result.extend(recent_messages)

        return result

    # ── 关键信息提取 ──

    def extract_key_info(self, messages: list[dict]) -> list[dict]:
        """
        从对话中提取关键信息。

        Args:
            messages: 消息列表

        Returns:
            关键信息列表，每项包含 {"topic": str, "content": str, "importance": float}
        """
        if not messages:
            return []

        conversation_text = self._format_messages(messages)

        if self.use_llm:
            return self._extract_key_info_with_llm(conversation_text)
        else:
            return self._extract_key_info_with_rules(conversation_text)

    def _extract_key_info_with_llm(self, conversation_text: str) -> list[dict]:
        """使用 LLM 提取关键信息"""
        client = self._get_llm_client()
        if client is None:
            return self._extract_key_info_with_rules(conversation_text)

        try:
            messages = [
                {"role": "system", "content": self.KEY_INFO_SYSTEM_PROMPT},
                {"role": "user", "content": f"请从以下对话中提取关键信息：\n\n{conversation_text}"},
            ]
            response = client.chat(messages, temperature=0.2, max_tokens=512)

            # 解析 JSON 响应
            response = response.strip()
            if response.startswith("```"):
                # 移除 markdown 代码块标记
                lines = response.split("\n")
                lines = [l for l in lines if not l.strip().startswith("```")]
                response = "\n".join(lines)

            key_info = json.loads(response)
            if isinstance(key_info, list):
                return key_info
            return []
        except (json.JSONDecodeError, Exception):
            return self._extract_key_info_with_rules(conversation_text)

    def _extract_key_info_with_rules(self, conversation_text: str) -> list[dict]:
        """使用规则方法提取关键信息"""
        key_info = []
        lines = conversation_text.split("\n")

        # 关键词模式
        important_patterns = [
            "需要", "必须", "重要", "关键", "目标", "需求",
            "问题", "错误", "注意", "确认", "决定",
        ]

        for line in lines:
            if not line.strip():
                continue

            # 检查是否包含重要关键词
            importance = 0.3
            for pattern in important_patterns:
                if pattern in line:
                    importance = 0.7
                    break

            # 提取用户消息作为潜在关键信息
            if "[用户]" in line:
                content = line.replace("[用户]", "").strip()
                if len(content) > 10:
                    key_info.append({
                        "topic": "用户输入",
                        "content": content[:100],
                        "importance": importance,
                    })

        return key_info[:10]  # 最多返回 10 条

    # ── 缓存管理 ──

    def clear_cache(self) -> None:
        """清空摘要缓存"""
        self._memory_cache.clear()

        # 清空文件缓存
        for cache_file in self.cache_dir.glob("*.json"):
            try:
                cache_file.unlink()
            except IOError:
                pass

    @property
    def cache_size(self) -> int:
        """当前缓存条目数"""
        return len(self._memory_cache)

    def __repr__(self) -> str:
        mode = "LLM" if self.use_llm else "规则"
        return f"Summarizer(mode={mode}, cache={self.cache_size})"
