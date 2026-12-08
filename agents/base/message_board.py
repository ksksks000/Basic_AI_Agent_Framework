"""
消息板模块：Agent 之间的通信枢纽。
所有 Agent 的输出都发布到消息板，其他 Agent 可以订阅和读取。
"""

from datetime import datetime


class MessageBoard:
    """
    共享消息板，Agent 之间的通信枢纽。
    每个 Agent 可以发布消息和读取其他 Agent 的消息。
    支持按 Agent 名称过滤消息。
    """

    def __init__(self):
        self._messages: list[dict] = []

    def post(self, sender: str, content: str, msg_type: str = "info") -> None:
        """
        发布消息到消息板。

        Args:
            sender: 发送者名称
            content: 消息内容
            msg_type: 消息类型 (info/task_result/plan)
        """
        self._messages.append({
            "sender": sender,
            "content": content,
            "type": msg_type,
            "timestamp": datetime.now().isoformat(),
        })

    def get_messages(self, sender: str = None, msg_type: str = None) -> list[dict]:
        """
        读取消息，可按发送者或类型过滤。
        """
        result = self._messages
        if sender:
            result = [m for m in result if m["sender"] == sender]
        if msg_type:
            result = [m for m in result if m["type"] == msg_type]
        return result

    def get_latest(self, n: int = 5) -> list[dict]:
        """获取最近 N 条消息"""
        return self._messages[-n:]

    def get_context_string(self, n: int = 10) -> str:
        """
        获取格式化的消息板上下文，用于注入 Prompt。
        """
        recent = self.get_latest(n)
        if not recent:
            return ""

        lines = []
        for msg in recent:
            lines.append(f"[{msg['sender']}] ({msg['type']}): {msg['content']}")
        return "\n".join(lines)

    def clear(self) -> None:
        self._messages = []

    @property
    def message_count(self) -> int:
        return len(self._messages)

    def __repr__(self) -> str:
        return f"MessageBoard(messages={self.message_count})"
