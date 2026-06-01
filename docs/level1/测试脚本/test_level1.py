"""
Level 1 测试脚本：单 Agent 对话系统
测试范围：Config / Conversation / LLMClient（需 API Key）
运行方式：python -m pytest tests/test_level1.py -v
         或 python docs/level1/测试脚本/test_level1.py（独立运行）
"""

import sys
import os
import pytest

project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, project_root)

from core.config import Config
from core.conversation import Conversation


class TestConfig:
    """Config 配置管理测试"""

    def test_config_singleton(self):
        c1 = Config()
        c2 = Config()
        assert c1 is c2, "Config 应为单例模式"

    def test_config_has_attributes(self):
        config = Config()
        assert hasattr(config, "llm_api_key")
        assert hasattr(config, "llm_base_url")
        assert hasattr(config, "llm_model")
        assert hasattr(config, "llm_temperature")
        assert hasattr(config, "llm_max_tokens")

    def test_config_defaults(self):
        config = Config()
        assert config.llm_base_url == os.getenv("LLM_BASE_URL", "https://api.deepseek.com")
        assert config.llm_model == os.getenv("LLM_MODEL", "deepseek-chat")
        assert isinstance(config.llm_temperature, float)
        assert isinstance(config.llm_max_tokens, int)

    def test_config_repr_masks_key(self):
        config = Config()
        repr_str = repr(config)
        if len(config.llm_api_key) > 8:
            assert "..." in repr_str, "API Key 在 repr 中应被脱敏"

    def test_config_is_configured(self):
        config = Config()
        assert isinstance(config.is_configured, bool)


class TestConversation:
    """Conversation 对话管理测试"""

    def test_empty_conversation(self):
        conv = Conversation()
        assert conv.message_count == 0
        assert conv.turn_count == 0
        assert conv.get_messages() == []

    def test_conversation_with_system_prompt(self):
        conv = Conversation(system_prompt="你是助手")
        assert conv.message_count == 1
        assert conv.turn_count == 0
        messages = conv.get_messages()
        assert messages[0]["role"] == "system"
        assert messages[0]["content"] == "你是助手"

    def test_add_user_message(self):
        conv = Conversation()
        conv.add_user_message("你好")
        assert conv.message_count == 1
        assert conv.turn_count == 1
        assert conv.get_messages()[0]["content"] == "你好"

    def test_add_assistant_message(self):
        conv = Conversation()
        conv.add_assistant_message("你好！有什么可以帮你的？")
        assert conv.message_count == 1
        assert conv.turn_count == 0

    def test_multi_turn_conversation(self):
        conv = Conversation(system_prompt="你是助手")
        conv.add_user_message("你好")
        conv.add_assistant_message("你好！")
        conv.add_user_message("今天天气如何？")
        conv.add_assistant_message("我无法获取实时天气。")
        assert conv.message_count == 5
        assert conv.turn_count == 2

    def test_get_last_response(self):
        conv = Conversation()
        assert conv.get_last_response() is None
        conv.add_user_message("你好")
        conv.add_assistant_message("你好！")
        assert conv.get_last_response() == "你好！"

    def test_clear_with_system_prompt(self):
        conv = Conversation(system_prompt="你是助手")
        conv.add_user_message("你好")
        conv.add_assistant_message("你好！")
        conv.clear(keep_system=True)
        assert conv.message_count == 1
        assert conv.get_messages()[0]["role"] == "system"

    def test_clear_without_system_prompt(self):
        conv = Conversation(system_prompt="你是助手")
        conv.add_user_message("你好")
        conv.clear(keep_system=False)
        assert conv.message_count == 0

    def test_get_messages_returns_copy(self):
        conv = Conversation()
        conv.add_user_message("你好")
        msgs = conv.get_messages()
        msgs.append({"role": "user", "content": "篡改"})
        assert conv.message_count == 1, "get_messages 应返回副本，修改不影响原数据"

    def test_conversation_repr(self):
        conv = Conversation(system_prompt="助手")
        conv.add_user_message("你好")
        repr_str = repr(conv)
        assert "turns=1" in repr_str
        assert "messages=2" in repr_str


class TestLLMClientInit:
    """LLMClient 初始化测试（不需要真实 API 调用）"""

    def test_llm_client_without_key_raises(self):
        original = os.environ.get("LLM_API_KEY")
        os.environ["LLM_API_KEY"] = "your_api_key_here"
        Config._loaded = False
        Config._instance = None
        try:
            from core.llm_client import LLMClient
            with pytest.raises(ValueError, match="API Key 未配置"):
                LLMClient()
        finally:
            if original:
                os.environ["LLM_API_KEY"] = original
            else:
                os.environ.pop("LLM_API_KEY", None)
            Config._loaded = False
            Config._instance = None


def run_standalone():
    """独立运行测试（不依赖 pytest）"""
    print("=" * 60)
    print("  Level 1 Test Report - Single Agent Chat System")
    print("=" * 60)

    passed = 0
    failed = 0
    errors = []

    test_classes = [TestConfig, TestConversation, TestLLMClientInit]
    for test_class in test_classes:
        instance = test_class()
        methods = [m for m in dir(instance) if m.startswith("test_")]
        for method_name in methods:
            test_name = f"{test_class.__name__}.{method_name}"
            try:
                getattr(instance, method_name)()
                print(f"  [PASS] {test_name}")
                passed += 1
            except Exception as e:
                print(f"  [FAIL] {test_name} - {e}")
                failed += 1
                errors.append((test_name, str(e)))

    print("\n" + "=" * 60)
    print(f"  Result: {passed} passed / {failed} failed / {passed + failed} total")
    print("=" * 60)

    if errors:
        print("\nFailure details:")
        for name, err in errors:
            print(f"  - {name}: {err}")

    return failed == 0


if __name__ == "__main__":
    success = run_standalone()
    sys.exit(0 if success else 1)
