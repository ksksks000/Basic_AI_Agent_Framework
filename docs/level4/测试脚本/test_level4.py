"""
Level 4 测试脚本：Multi-Agent Framework
测试范围：Task / MessageBoard / WorkerAgent / AgentManager
运行方式：python -m pytest tests/test_level4.py -v
         或 python docs/level4/测试脚本/test_level4.py（独立运行）
"""

import sys
import os
import pytest

project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, project_root)

from agents.base import Task, MessageBoard, WorkerAgent


class TestTask:
    """Task 任务定义测试"""

    def test_task_creation(self):
        task = Task(task_id="t1", description="搜索AI信息", assigned_to="Researcher")
        assert task.task_id == "t1"
        assert task.description == "搜索AI信息"
        assert task.assigned_to == "Researcher"
        assert task.status == "pending"
        assert task.result is None

    def test_task_complete(self):
        task = Task(task_id="t1", description="test", assigned_to="R")
        task.complete("搜索结果：AI是...")
        assert task.status == "completed"
        assert task.result == "搜索结果：AI是..."

    def test_task_fail(self):
        task = Task(task_id="t1", description="test", assigned_to="R")
        task.fail("网络错误")
        assert task.status == "failed"
        assert task.result == "网络错误"

    def test_task_repr(self):
        task = Task(task_id="t1", description="test", assigned_to="R")
        repr_str = repr(task)
        assert "t1" in repr_str
        assert "R" in repr_str
        assert "pending" in repr_str


class TestMessageBoard:
    """MessageBoard 消息板测试"""

    def setup_method(self):
        self.board = MessageBoard()

    def test_post_and_get(self):
        self.board.post("Manager", "分配任务", msg_type="info")
        self.board.post("Researcher", "搜索结果", msg_type="task_result")
        assert self.board.message_count == 2

    def test_get_by_sender(self):
        self.board.post("Manager", "msg1", msg_type="info")
        self.board.post("Researcher", "msg2", msg_type="task_result")
        msgs = self.board.get_messages(sender="Researcher")
        assert len(msgs) == 1
        assert msgs[0]["content"] == "msg2"

    def test_get_by_type(self):
        self.board.post("Manager", "msg1", msg_type="plan")
        self.board.post("Researcher", "msg2", msg_type="task_result")
        self.board.post("Writer", "msg3", msg_type="task_result")
        msgs = self.board.get_messages(msg_type="task_result")
        assert len(msgs) == 2

    def test_get_latest(self):
        for i in range(10):
            self.board.post("Agent", f"msg{i}", msg_type="info")
        latest = self.board.get_latest(3)
        assert len(latest) == 3
        assert latest[-1]["content"] == "msg9"

    def test_get_context_string(self):
        self.board.post("Manager", "开始任务", msg_type="plan")
        self.board.post("Researcher", "搜索完成", msg_type="task_result")
        context = self.board.get_context_string()
        assert "Manager" in context
        assert "Researcher" in context

    def test_clear(self):
        self.board.post("A", "test", msg_type="info")
        self.board.clear()
        assert self.board.message_count == 0

    def test_empty_board_context(self):
        context = self.board.get_context_string()
        assert context == ""

    def test_repr(self):
        self.board.post("A", "test", msg_type="info")
        repr_str = repr(self.board)
        assert "MessageBoard" in repr_str
        assert "1" in repr_str


class TestWorkerAgent:
    """WorkerAgent 工作Agent测试（不需要真实API）"""

    def test_worker_agent_creation(self):
        board = MessageBoard()
        worker = WorkerAgent.__new__(WorkerAgent)
        worker.name = "TestWorker"
        worker.role_description = "Test role"
        worker.message_board = board
        assert worker.name == "TestWorker"
        assert worker.message_board is board

    def test_task_execution_posts_to_board(self):
        board = MessageBoard()
        task = Task(task_id="t1", description="test task", assigned_to="TestWorker")
        worker = WorkerAgent.__new__(WorkerAgent)
        worker.name = "TestWorker"
        worker.role_description = "Test"
        worker.message_board = board
        worker.conversation = None
        worker._last_result = None

        original_run = WorkerAgent.run
        WorkerAgent.run = lambda self, x: "Task completed successfully"
        try:
            result = worker.execute_task(task)
            assert task.status == "completed"
            assert board.message_count >= 1
        finally:
            WorkerAgent.run = original_run


class TestAgentManagerInit:
    """AgentManager 初始化测试（不需要真实API调用）"""

    def test_manager_parse_plan_response_valid(self):
        from agents.manager import AgentManager
        manager = AgentManager.__new__(AgentManager)

        response = '{"needs_decomposition": true, "plan": [{"step": 1, "agent": "Researcher", "task": "搜索"}]}'
        result = manager._parse_plan_response(response)
        assert result["needs_decomposition"] is True
        assert len(result["plan"]) == 1

    def test_manager_parse_plan_response_with_text(self):
        from agents.manager import AgentManager
        manager = AgentManager.__new__(AgentManager)

        response = 'Here is the plan:\n```json\n{"needs_decomposition": false, "direct_answer": "42"}\n```'
        result = manager._parse_plan_response(response)
        assert result["needs_decomposition"] is False

    def test_manager_parse_plan_response_invalid(self):
        from agents.manager import AgentManager
        manager = AgentManager.__new__(AgentManager)

        response = "This is not JSON at all"
        result = manager._parse_plan_response(response)
        assert result["needs_decomposition"] is False

    def test_manager_parse_plan_no_decomposition(self):
        from agents.manager import AgentManager
        manager = AgentManager.__new__(AgentManager)

        response = '{"needs_decomposition": false, "direct_answer": "Hello!"}'
        result = manager._parse_plan_response(response)
        assert result["needs_decomposition"] is False
        assert result["direct_answer"] == "Hello!"


def run_standalone():
    print("=" * 60)
    print("  Level 4 Test Report - Multi-Agent Framework")
    print("=" * 60)

    passed = 0
    failed = 0
    errors = []

    test_classes = [TestTask, TestMessageBoard, TestWorkerAgent, TestAgentManagerInit]
    for test_class in test_classes:
        instance = test_class()
        methods = [m for m in dir(instance) if m.startswith("test_")]
        for method_name in methods:
            if method_name in ("setup_method", "teardown_method"):
                continue
            test_name = f"{test_class.__name__}.{method_name}"
            try:
                if hasattr(instance, "setup_method"):
                    instance.setup_method()
                getattr(instance, method_name)()
                print(f"  [PASS] {test_name}")
                passed += 1
            except Exception as e:
                print(f"  [FAIL] {test_name} - {e}")
                failed += 1
                errors.append((test_name, str(e)))
            finally:
                if hasattr(instance, "teardown_method"):
                    instance.teardown_method()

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
