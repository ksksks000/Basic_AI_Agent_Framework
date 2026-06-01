from agents.base import WorkerAgent, MessageBoard

RESEARCHER_PROMPT = """你是一个专业的研究员 Agent。你的职责是：
1. 搜索和收集与任务相关的信息
2. 使用 web_search 工具搜索网络信息
3. 使用 get_current_time 获取时间信息
4. 使用 calculator 进行数值计算
5. 整理和总结你找到的信息

输出要求：
- 提供结构化的研究结果
- 标注信息来源
- 如果信息不足，明确指出
"""


def create_researcher(message_board: MessageBoard = None, **kwargs) -> WorkerAgent:
    return WorkerAgent(
        name="Researcher",
        role_description=RESEARCHER_PROMPT,
        message_board=message_board,
        **kwargs,
    )
