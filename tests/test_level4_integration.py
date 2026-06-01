"""
Level 4 复杂任务集成测试：完整 Multi-Agent 协作流程
使用 Mock 替代真实 LLM API 调用，无需 API Key 即可验证 Plan-Solve 管线。

测试场景：
  场景1: "帮我写一篇关于AI的短文" — 需要拆解（Researcher + Writer 协作）
  场景2: "你好" — 简单问题，不需要拆解
  场景3: "搜索一下 Python 的特点" — 只需 Researcher
  场景4: "帮我算一下 25*4 并搜索 ReAct 是什么" — 多步骤任务

运行方式：python tests/test_level4_integration.py
"""

import sys
import os
import json
import time
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agents.base import Task, MessageBoard, WorkerAgent
from agents.manager import AgentManager
from core.config import Config
from core.llm_client import LLMClient
from tools.registry import global_registry


MOCK_RESEARCH_RESULT = """## AI 调研结果

### AI 的发展历史
人工智能（AI）的发展可以追溯到1956年的达特茅斯会议。经历了以下重要阶段：
- 1950s-1970s：早期探索，图灵测试提出
- 1980s：专家系统时代
- 1990s-2000s：机器学习兴起
- 2010s至今：深度学习革命

### AI 的核心技术
- 机器学习：从数据中自动学习规律
- 深度学习：多层神经网络进行特征学习
- 自然语言处理：理解和生成人类语言
- 计算机视觉：理解和分析图像
- 强化学习：通过交互学习最优策略

### AI Agent
AI Agent 是当前 AI 应用的重要方向，具备使用工具、记忆上下文、规划任务等能力。
ReAct 范式让 Agent 交替进行推理和行动，逐步解决复杂问题。
"""

MOCK_WRITER_RESULT = """# 人工智能：从梦想到现实

## 引言
人工智能，这个曾经只存在于科幻小说中的概念，如今已经深入到我们生活的方方面面。从智能手机上的语音助手到自动驾驶汽车，AI 正在以前所未有的速度改变着世界。

## 发展历程
人工智能的发展并非一帆风顺。1956年，在达特茅斯会议上，一群富有远见的科学家首次提出了"人工智能"的概念。此后，AI 经历了多次起伏：从早期的符号推理，到80年代的专家系统，再到如今的深度学习革命，每一次突破都让我们离真正的智能更近一步。

## 核心技术
当今 AI 的核心驱动力是深度学习。通过模拟人脑神经网络的结构，深度学习模型能够从海量数据中自动提取特征，完成图像识别、语言翻译等复杂任务。特别是大语言模型的出现，展现出了惊人的语言理解和生成能力。

## AI Agent：智能的新形态
AI Agent 代表了 AI 应用的最新方向。与传统的对话系统不同，AI Agent 具备使用工具、记忆上下文、规划任务的能力。通过 ReAct 范式，Agent 能够交替进行推理和行动，逐步解决复杂问题，这标志着 AI 从被动应答走向主动执行。

## 结语
人工智能正在从"能说话"走向"能做事"。随着技术的不断进步，我们有理由相信，AI 将成为人类最强大的合作伙伴，帮助我们解决更多复杂的现实问题。
"""


def create_mock_llm_client():
    """创建 Mock LLM Client，模拟不同场景的 API 响应"""
    mock_client = MagicMock(spec=LLMClient)
    mock_client.config = Config()
    mock_client.config.llm_model = "mock-model"
    mock_client.config.llm_temperature = 0.7
    mock_client.config.llm_max_tokens = 2048

    return mock_client


def create_mock_completion(content, tool_calls=None):
    """创建 Mock API 响应对象"""
    mock_message = MagicMock()
    mock_message.content = content
    mock_message.tool_calls = tool_calls
    mock_message.model_dump.return_value = {
        "role": "assistant",
        "content": content,
    }

    mock_choice = MagicMock()
    mock_choice.message = mock_message

    mock_response = MagicMock()
    mock_response.choices = [mock_choice]

    return mock_response


def run_scenario_1():
    """
    场景1: "帮我写一篇关于AI的短文"
    预期：Manager 拆解为 Researcher + Writer 两个子任务
    """
    print("\n" + "=" * 70)
    print("  Scenario 1: Write an article about AI (Complex - Decomposition)")
    print("=" * 70)

    board = MessageBoard()
    mock_llm = create_mock_llm_client()

    plan_json = json.dumps({
        "needs_decomposition": True,
        "plan": [
            {"step": 1, "agent": "Researcher", "task": "搜索AI的发展历史和核心技术"},
            {"step": 2, "agent": "Writer", "task": "基于搜索结果写一篇关于AI的短文"},
        ]
    }, ensure_ascii=False)

    call_count = {"n": 0}

    def mock_chat(messages, **kwargs):
        call_count["n"] += 1
        return plan_json if call_count["n"] == 1 else "fallback answer"

    mock_llm.chat = mock_chat

    def mock_create(**kwargs):
        msg_content = ""
        for m in kwargs.get("messages", []):
            if isinstance(m, dict) and m.get("role") == "user":
                content = m.get("content", "")
                if "搜索" in content or "调研" in content or "AI" in content:
                    msg_content = "research"
                elif "写" in content or "文章" in content:
                    msg_content = "writer"
                else:
                    msg_content = "direct"

        if msg_content == "research":
            return create_mock_completion(MOCK_RESEARCH_RESULT)
        elif msg_content == "writer":
            return create_mock_completion(MOCK_WRITER_RESULT)
        else:
            return create_mock_completion("这是直接回答。")

    mock_llm.client = MagicMock()
    mock_llm.client.chat.completions.create = mock_create

    manager = AgentManager.__new__(AgentManager)
    manager.config = Config()
    manager.llm_client = mock_llm
    manager.tool_registry = global_registry
    manager.rag_module = None
    manager.conversation_store = None
    manager.message_board = board
    manager.conversation = MagicMock()
    manager.conversation.add_user_message = MagicMock()
    manager.conversation.add_assistant_message = MagicMock()
    manager._task_history = []
    manager._current_session_id = None

    manager._init_workers()

    for worker in manager.workers.values():
        worker.conversation = MagicMock()
        worker.conversation.add_user_message = MagicMock()
        worker.conversation.add_assistant_message = MagicMock()
        worker.conversation.get_last_response = MagicMock(return_value=MOCK_WRITER_RESULT)

    start_time = time.time()
    result = manager.run("帮我写一篇关于AI的短文")
    elapsed = time.time() - start_time

    print(f"\n  Input:       帮我写一篇关于AI的短文")
    print(f"  Decomposed:  {result['decomposed']}")
    print(f"  Plan steps:  {len(result['plan'])}")
    print(f"  Tasks done:  {len(result['tasks'])}")
    print(f"  Board msgs:  {result['board_messages']}")
    print(f"  Elapsed:     {elapsed:.2f}s")

    print(f"\n  Plan details:")
    for step in result["plan"]:
        print(f"    Step {step.get('step')}: {step.get('agent')} -> {step.get('task')[:40]}...")

    print(f"\n  Task results:")
    for task in result["tasks"]:
        status = "OK" if task["status"] == "completed" else "FAIL"
        print(f"    [{status}] {task['agent']}: {task['description'][:40]}...")

    print(f"\n  Message Board:")
    for msg in board.get_latest(10):
        preview = msg["content"][:60]
        print(f"    [{msg['sender']}] ({msg['type']}): {preview}...")

    print(f"\n  Final response preview ({len(result['response'])} chars):")
    preview = result["response"][:200]
    print(f"    {preview}...")

    checks = {
        "decomposed": result["decomposed"] is True,
        "has_plan": len(result["plan"]) >= 2,
        "tasks_completed": all(t["status"] == "completed" for t in result["tasks"]),
        "has_researcher": any(t["agent"] == "Researcher" for t in result["tasks"]),
        "has_writer": any(t["agent"] == "Writer" for t in result["tasks"]),
        "board_has_messages": result["board_messages"] > 0,
        "response_not_empty": len(result["response"]) > 0,
    }

    print(f"\n  Checks:")
    all_pass = True
    for name, passed in checks.items():
        icon = "PASS" if passed else "FAIL"
        print(f"    [{icon}] {name}")
        if not passed:
            all_pass = False

    return all_pass


def run_scenario_2():
    """
    场景2: "你好" — 简单问题，不需要拆解
    """
    print("\n" + "=" * 70)
    print("  Scenario 2: Simple greeting (No decomposition)")
    print("=" * 70)

    board = MessageBoard()
    mock_llm = create_mock_llm_client()

    plan_json = json.dumps({
        "needs_decomposition": False,
        "direct_answer": "你好！我是AI助手，有什么可以帮你的吗？"
    }, ensure_ascii=False)

    mock_llm.chat = MagicMock(return_value=plan_json)
    mock_llm.client = MagicMock()
    mock_llm.client.chat.completions.create = MagicMock(
        return_value=create_mock_completion("你好！我是AI助手，有什么可以帮你的吗？")
    )

    manager = AgentManager.__new__(AgentManager)
    manager.config = Config()
    manager.llm_client = mock_llm
    manager.tool_registry = global_registry
    manager.rag_module = None
    manager.conversation_store = None
    manager.message_board = board
    manager.conversation = MagicMock()
    manager.conversation.add_user_message = MagicMock()
    manager.conversation.add_assistant_message = MagicMock()
    manager._task_history = []
    manager._current_session_id = None
    manager._init_workers()

    result = manager.run("你好")

    print(f"\n  Input:       你好")
    print(f"  Decomposed:  {result['decomposed']}")
    print(f"  Plan steps:  {len(result['plan'])}")
    print(f"  Response:    {result['response'][:80]}...")

    checks = {
        "not_decomposed": result["decomposed"] is False,
        "no_plan": len(result["plan"]) == 0,
        "no_tasks": len(result["tasks"]) == 0,
        "response_not_empty": len(result["response"]) > 0,
    }

    print(f"\n  Checks:")
    all_pass = True
    for name, passed in checks.items():
        icon = "PASS" if passed else "FAIL"
        print(f"    [{icon}] {name}")
        if not passed:
            all_pass = False

    return all_pass


def run_scenario_3():
    """
    场景3: "搜索一下 Python 的特点" — 只需 Researcher
    """
    print("\n" + "=" * 70)
    print("  Scenario 3: Research-only task")
    print("=" * 70)

    board = MessageBoard()
    mock_llm = create_mock_llm_client()

    plan_json = json.dumps({
        "needs_decomposition": True,
        "plan": [
            {"step": 1, "agent": "Researcher", "task": "搜索Python编程语言的特点和优势"},
        ]
    }, ensure_ascii=False)

    call_count = {"n": 0}
    def mock_chat(messages, **kwargs):
        call_count["n"] += 1
        return plan_json if call_count["n"] == 1 else "Python is great."

    mock_llm.chat = mock_chat
    mock_llm.client = MagicMock()
    mock_llm.client.chat.completions.create = MagicMock(
        return_value=create_mock_completion("Python的特点：1.简洁易读 2.丰富的库 3.动态类型 4.跨平台")
    )

    manager = AgentManager.__new__(AgentManager)
    manager.config = Config()
    manager.llm_client = mock_llm
    manager.tool_registry = global_registry
    manager.rag_module = None
    manager.conversation_store = None
    manager.message_board = board
    manager.conversation = MagicMock()
    manager.conversation.add_user_message = MagicMock()
    manager.conversation.add_assistant_message = MagicMock()
    manager._task_history = []
    manager._current_session_id = None
    manager._init_workers()

    for worker in manager.workers.values():
        worker.conversation = MagicMock()
        worker.conversation.add_user_message = MagicMock()
        worker.conversation.add_assistant_message = MagicMock()
        worker.conversation.get_last_response = MagicMock(return_value="Python research result")

    result = manager.run("搜索一下Python的特点")

    print(f"\n  Input:       搜索一下Python的特点")
    print(f"  Decomposed:  {result['decomposed']}")
    print(f"  Plan steps:  {len(result['plan'])}")
    print(f"  Tasks done:  {len(result['tasks'])}")

    checks = {
        "decomposed": result["decomposed"] is True,
        "single_step": len(result["plan"]) == 1,
        "only_researcher": all(t["agent"] == "Researcher" for t in result["tasks"]),
        "tasks_completed": all(t["status"] == "completed" for t in result["tasks"]),
    }

    print(f"\n  Checks:")
    all_pass = True
    for name, passed in checks.items():
        icon = "PASS" if passed else "FAIL"
        print(f"    [{icon}] {name}")
        if not passed:
            all_pass = False

    return all_pass


def run_scenario_4():
    """
    场景4: "帮我算一下 25*4 并搜索 ReAct 是什么" — 多步骤任务
    """
    print("\n" + "=" * 70)
    print("  Scenario 4: Multi-step task (calc + search)")
    print("=" * 70)

    board = MessageBoard()
    mock_llm = create_mock_llm_client()

    plan_json = json.dumps({
        "needs_decomposition": True,
        "plan": [
            {"step": 1, "agent": "Researcher", "task": "计算25*4的结果，并搜索ReAct范式是什么"},
        ]
    }, ensure_ascii=False)

    call_count = {"n": 0}
    def mock_chat(messages, **kwargs):
        call_count["n"] += 1
        return plan_json if call_count["n"] == 1 else "done"

    mock_llm.chat = mock_chat

    def mock_create(**kwargs):
        return create_mock_completion("25*4=100, ReAct是一种将推理和行动结合的AI范式")

    mock_llm.client = MagicMock()
    mock_llm.client.chat.completions.create = mock_create

    manager = AgentManager.__new__(AgentManager)
    manager.config = Config()
    manager.llm_client = mock_llm
    manager.tool_registry = global_registry
    manager.rag_module = None
    manager.conversation_store = None
    manager.message_board = board
    manager.conversation = MagicMock()
    manager.conversation.add_user_message = MagicMock()
    manager.conversation.add_assistant_message = MagicMock()
    manager._task_history = []
    manager._current_session_id = None
    manager._init_workers()

    for worker in manager.workers.values():
        worker.conversation = MagicMock()
        worker.conversation.add_user_message = MagicMock()
        worker.conversation.add_assistant_message = MagicMock()
        worker.conversation.get_last_response = MagicMock(return_value="25*4=100, ReAct是推理+行动范式")

    result = manager.run("帮我算一下25*4并搜索ReAct是什么")

    print(f"\n  Input:       帮我算一下25*4并搜索ReAct是什么")
    print(f"  Decomposed:  {result['decomposed']}")
    print(f"  Tasks done:  {len(result['tasks'])}")
    print(f"  Response:    {result['response'][:80]}...")

    checks = {
        "decomposed": result["decomposed"] is True,
        "tasks_completed": all(t["status"] == "completed" for t in result["tasks"]),
        "response_not_empty": len(result["response"]) > 0,
    }

    print(f"\n  Checks:")
    all_pass = True
    for name, passed in checks.items():
        icon = "PASS" if passed else "FAIL"
        print(f"    [{icon}] {name}")
        if not passed:
            all_pass = False

    return all_pass


def main():
    print("=" * 70)
    print("  Level 4 Multi-Agent Integration Test")
    print("  Testing Plan-and-Solve Pipeline with Mock LLM")
    print("=" * 70)

    scenarios = [
        ("Scenario 1: Complex (Researcher+Writer)", run_scenario_1),
        ("Scenario 2: Simple (Direct Answer)", run_scenario_2),
        ("Scenario 3: Research-only", run_scenario_3),
        ("Scenario 4: Multi-step", run_scenario_4),
    ]

    results = {}
    for name, func in scenarios:
        try:
            results[name] = func()
        except Exception as e:
            print(f"\n  [ERROR] {name} raised exception: {e}")
            import traceback
            traceback.print_exc()
            results[name] = False

    print("\n" + "=" * 70)
    print("  FINAL SUMMARY")
    print("=" * 70)

    total = len(results)
    passed = sum(1 for v in results.values() if v)

    for name, result in results.items():
        icon = "PASS" if result else "FAIL"
        print(f"  [{icon}] {name}")

    print(f"\n  Total: {passed}/{total} scenarios passed")
    print("=" * 70)

    return passed == total


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
