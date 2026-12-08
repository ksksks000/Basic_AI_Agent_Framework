"""
任务定义模块：描述一个需要 Agent 完成的子任务。
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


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
