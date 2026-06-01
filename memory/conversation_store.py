"""
对话历史持久化存储模块。
支持将 Conversation 的消息列表保存到 JSON 文件，以及从文件加载恢复。
支持多会话管理：每个会话有唯一 ID，可列出/切换/删除会话。
"""

import json
import uuid
from datetime import datetime
from pathlib import Path
from core.conversation import Conversation


class ConversationStore:
    """
    对话历史持久化管理器。
    存储格式：每个会话一个 JSON 文件，包含元数据和消息列表。
    目录结构：data/conversations/session_{id}.json
    """

    def __init__(self, storage_dir: str = None):
        if storage_dir is None:
            storage_dir = str(
                Path(__file__).resolve().parent.parent / "data" / "conversations"
            )
        self.storage_dir = Path(storage_dir)
        self.storage_dir.mkdir(parents=True, exist_ok=True)

    def save(self, conversation: Conversation, session_id: str = None) -> str:
        """
        保存对话历史到 JSON 文件。

        Args:
            conversation: Conversation 实例
            session_id: 会话 ID，若为 None 则自动生成

        Returns:
            保存的会话 ID
        """
        if session_id is None:
            session_id = datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:6]

        filepath = self.storage_dir / f"session_{session_id}.json"

        data = {
            "session_id": session_id,
            "created_at": datetime.now().isoformat(),
            "message_count": conversation.message_count,
            "turn_count": conversation.turn_count,
            "messages": conversation.get_messages(),
        }

        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

        return session_id

    def load(self, session_id: str) -> Conversation:
        """
        从 JSON 文件加载对话历史。

        Args:
            session_id: 会话 ID

        Returns:
            恢复的 Conversation 实例

        Raises:
            FileNotFoundError: 会话文件不存在
        """
        filepath = self.storage_dir / f"session_{session_id}.json"
        if not filepath.exists():
            raise FileNotFoundError(f"会话文件不存在: {filepath}")

        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)

        conversation = Conversation()
        conversation.messages = data["messages"]
        return conversation

    def list_sessions(self) -> list[dict]:
        """
        列出所有已保存的会话摘要信息。

        Returns:
            会话列表，每项包含 session_id, created_at, message_count, turn_count
        """
        sessions = []
        for filepath in sorted(self.storage_dir.glob("session_*.json")):
            try:
                with open(filepath, "r", encoding="utf-8") as f:
                    data = json.load(f)
                sessions.append({
                    "session_id": data.get("session_id", filepath.stem),
                    "created_at": data.get("created_at", "unknown"),
                    "message_count": data.get("message_count", 0),
                    "turn_count": data.get("turn_count", 0),
                })
            except (json.JSONDecodeError, KeyError):
                continue
        return sessions

    def delete_session(self, session_id: str) -> bool:
        """
        删除指定会话文件。

        Returns:
            是否删除成功
        """
        filepath = self.storage_dir / f"session_{session_id}.json"
        if filepath.exists():
            filepath.unlink()
            return True
        return False

    def get_latest_session_id(self) -> str | None:
        """
        获取最近一次保存的会话 ID。

        Returns:
            最近的 session_id，若无则返回 None
        """
        sessions = self.list_sessions()
        if sessions:
            return sessions[-1]["session_id"]
        return None
