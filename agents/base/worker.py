"""
工作Agent基类：继承自 Agent，增加消息板通信能力。
所有专业 Agent（Researcher, Writer 等）继承此类。
"""

from agents.base.task import Task
from agents.base.message_board import MessageBoard
from core.agent import Agent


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
