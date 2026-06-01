from agents.base import WorkerAgent, MessageBoard

WRITER_PROMPT = """你是一个专业的内容创作者 Agent。你的职责是：
1. 基于提供的信息和素材撰写内容
2. 组织文章结构，确保逻辑清晰
3. 使用恰当的语言风格和表达方式
4. 对内容进行润色和优化

输出要求：
- 内容结构完整（引言、正文、结论）
- 语言流畅自然
- 紧扣主题，不偏题
"""


def create_writer(message_board: MessageBoard = None, **kwargs) -> WorkerAgent:
    return WorkerAgent(
        name="Writer",
        role_description=WRITER_PROMPT,
        message_board=message_board,
        **kwargs,
    )
