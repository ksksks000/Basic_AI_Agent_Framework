"""
Agent 基类：整合 LLMClient + Conversation + ReAct + ToolRegistry + RAG。
Agent 是用户交互的核心入口，封装了完整的 ReAct 推理循环。
Level 3 新增：RAG 上下文注入、对话历史截断、会话持久化。
"""

from core.config import Config
from core.llm_client import LLMClient
from core.conversation import Conversation
from core.react import ReActEngine, REACT_SYSTEM_PROMPT
from tools.registry import ToolRegistry, global_registry

RAG_CONTEXT_TEMPLATE = """
=== 知识库检索结果 ===
以下是从知识库中检索到的与用户问题相关的文档片段，请参考这些信息回答问题。
如果检索结果与问题无关，请忽略并基于你自身的知识回答。

{context}
=== 知识库检索结果结束 ===
"""

MAX_CONTEXT_MESSAGES = 20


class Agent:
    """
    单 Agent 实现，具备工具调用和 RAG 检索能力。
    通过 ReAct 范式驱动 LLM 进行思考和工具调用。
    Level 3 新增：对话前自动检索知识库，将相关文档注入 Prompt。
    """

    def __init__(
        self,
        name: str = "Assistant",
        llm_client: LLMClient = None,
        tool_registry: ToolRegistry = None,
        system_prompt: str = None,
        max_iterations: int = 5,
        rag_module=None,
        conversation_store=None,
    ):
        self.name = name
        self.config = Config()

        if llm_client:
            self.llm_client = llm_client
        elif self.config.is_configured:
            self.llm_client = LLMClient(self.config)
        else:
            raise ValueError("LLM API Key 未配置！请在 .env 中设置 LLM_API_KEY")

        self.tool_registry = tool_registry or global_registry
        self.conversation = Conversation(
            system_prompt=system_prompt or REACT_SYSTEM_PROMPT
        )
        self.react_engine = ReActEngine(
            llm_client=self.llm_client,
            tool_registry=self.tool_registry,
            max_iterations=max_iterations,
        )
        self.rag_module = rag_module
        self.conversation_store = conversation_store
        self._last_result = None
        self._current_session_id = None

    def run(self, user_input: str, stream: bool = False) -> str:
        """
        处理用户输入，执行 ReAct 循环，返回最终回复。
        Level 3 新增：对话前自动检索知识库，注入上下文。

        Args:
            user_input: 用户输入文本
            stream: 是否流式输出

        Returns:
            Agent 的最终回复文本
        """
        self.conversation.add_user_message(user_input)

        messages = self._build_messages_with_rag(user_input)

        result = self.react_engine.run(
            messages=messages,
            stream=stream,
        )

        self._last_result = result
        self.conversation.add_assistant_message(result["response"])

        if self.conversation_store:
            self._auto_save()

        return result["response"]

    def _build_messages_with_rag(self, user_input: str) -> list[dict]:
        """
        构建包含 RAG 上下文的消息列表。
        流程：截断历史 → 检索知识库 → 注入上下文 → 返回完整消息列表
        """
        messages = self._trim_messages(self.conversation.get_messages())

        if self.rag_module and self.rag_module.document_count > 0:
            context = self.rag_module.get_context_for_query(user_input, top_k=3)
            if context:
                context_message = {
                    "role": "system",
                    "content": RAG_CONTEXT_TEMPLATE.format(context=context),
                }
                system_msgs = [m for m in messages if m["role"] == "system"]
                other_msgs = [m for m in messages if m["role"] != "system"]
                messages = system_msgs + [context_message] + other_msgs

        return messages

    def _trim_messages(self, messages: list[dict]) -> list[dict]:
        """
        滑动窗口截断策略：保留系统消息 + 最近 N 条消息。
        解决 Level 1 遗留的对话历史无限增长问题。
        """
        if len(messages) <= MAX_CONTEXT_MESSAGES:
            return messages

        system_msgs = [m for m in messages if m["role"] == "system"]
        non_system_msgs = [m for m in messages if m["role"] != "system"]

        keep_count = MAX_CONTEXT_MESSAGES - len(system_msgs)
        trimmed = non_system_msgs[-keep_count:]

        return system_msgs + trimmed

    def _auto_save(self):
        """自动保存对话历史"""
        try:
            self._current_session_id = self.conversation_store.save(
                self.conversation, session_id=self._current_session_id
            )
        except Exception:
            pass

    def load_session(self, session_id: str) -> bool:
        """
        加载历史会话。

        Returns:
            是否加载成功
        """
        if not self.conversation_store:
            return False
        try:
            self.conversation = self.conversation_store.load(session_id)
            self._current_session_id = session_id
            return True
        except FileNotFoundError:
            return False

    @property
    def last_trace(self) -> list:
        if self._last_result:
            return self._last_result.get("trace", [])
        return []

    @property
    def last_tool_calls(self) -> list:
        if self._last_result:
            return self._last_result.get("tool_calls", [])
        return []

    @property
    def last_iterations(self) -> int:
        if self._last_result:
            return self._last_result.get("iterations", 0)
        return 0

    def clear_conversation(self):
        self.conversation.clear(keep_system=True)
        self._current_session_id = None

    def __repr__(self) -> str:
        rag_info = f", rag_chunks={self.rag_module.document_count}" if self.rag_module else ""
        return (
            f"Agent(name={self.name}, "
            f"tools={self.tool_registry.tool_names}, "
            f"turns={self.conversation.turn_count}{rag_info})"
        )
