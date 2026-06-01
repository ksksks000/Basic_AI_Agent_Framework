class Conversation:
    """
    对话管理类，维护消息列表，支持系统提示词和多轮对话。
    设计原则：单一职责，仅管理消息的增删查，不涉及 LLM 调用逻辑。
    """

    def __init__(self, system_prompt: str = None):
        self.messages: list[dict] = []
        if system_prompt:
            self.messages.append({"role": "system", "content": system_prompt})

    def add_user_message(self, content: str) -> None:
        self.messages.append({"role": "user", "content": content})

    def add_assistant_message(self, content: str) -> None:
        self.messages.append({"role": "assistant", "content": content})

    def get_messages(self) -> list[dict]:
        return list(self.messages)

    def get_last_response(self) -> str | None:
        for msg in reversed(self.messages):
            if msg["role"] == "assistant":
                return msg["content"]
        return None

    def clear(self, keep_system: bool = True) -> None:
        if keep_system:
            self.messages = [m for m in self.messages if m["role"] == "system"]
        else:
            self.messages = []

    @property
    def turn_count(self) -> int:
        return sum(1 for m in self.messages if m["role"] == "user")

    @property
    def message_count(self) -> int:
        return len(self.messages)

    def __repr__(self) -> str:
        roles = [m["role"] for m in self.messages]
        return f"Conversation(turns={self.turn_count}, messages={self.message_count}, roles={roles})"
