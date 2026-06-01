"""
多智能体基础模块：消息板、任务定义、Agent 通信机制。
消息板是 Agent 之间通信的核心枢纽，所有 Agent 的输出都发布到消息板，
其他 Agent 可以订阅和读取。
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional
from core.agent import Agent


@dataclass
class Task:
    """
    任务定义，描述一个需要 Agent 完成的子任务。
    """
    task_id: str
    description: str
    assigned_to: str
    status: str = "pending"
    result: Optional[str] = None
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())

    def complete(self, result: str):
        self.status = "completed"
        self.result = result

    def fail(self, reason: str):
        self.status = "failed"
        self.result = reason

    def __repr__(self) -> str:
        return f"Task(id={self.task_id}, to={self.assigned_to}, status={self.status})"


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


class WorkerAgent(Agent):
    """
    工作Agent基类，继承自 Agent，增加消息板通信能力。
    所有专业 Agent（Researcher, Writer 等）继承此类。
    """

    def __init__(
        self,
        name: str,
        role_description: str,
        message_board: MessageBoard = None,
        **kwargs,
    ):
        super().__init__(name=name, system_prompt=role_description, **kwargs)
        self.role_description = role_description
        self.message_board = message_board

    def execute_task(self, task: Task) -> str:
        """
        执行分配的任务，将结果发布到消息板。

        Args:
            task: 要执行的任务

        Returns:
            任务执行结果
        """
        if self.message_board:
            self.message_board.post(
                sender=self.name,
                content=f"开始执行任务: {task.description}",
                msg_type="info",
            )

        try:
            result = self.run(task.description)
            task.complete(result)

            if self.message_board:
                self.message_board.post(
                    sender=self.name,
                    content=result,
                    msg_type="task_result",
                )
        except Exception as e:
            error_msg = f"任务执行失败: {e}"
            task.fail(error_msg)
            if self.message_board:
                self.message_board.post(
                    sender=self.name,
                    content=error_msg,
                    msg_type="error",
                )
            result = error_msg

        return result

    def __repr__(self) -> str:
        return f"WorkerAgent(name={self.name}, role={self.role_description[:30]}...)"
