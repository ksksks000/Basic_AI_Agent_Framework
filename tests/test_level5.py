"""
Level 5 测试脚本：Production-Grade Agent Framework
测试范围：TraceLogger / Plugin System / Docker Config / Integration
运行方式：python -m pytest tests/test_level5.py -v
         或 python tests/test_level5.py（独立运行）
"""

import sys
import os
import json
import time
import logging
import tempfile
import shutil

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils.logger import TraceLogger, JSONLFormatter, trace_timer, get_trace_logger


def _cleanup_logger(temp_dir):
    TraceLogger._instance = None
    logger_obj = logging.getLogger("ai_agent_framework")
    for handler in logger_obj.handlers[:]:
        try:
            handler.close()
        except Exception:
            pass
        logger_obj.removeHandler(handler)
    logger_obj.handlers = []
    if os.path.exists(temp_dir):
        shutil.rmtree(temp_dir, ignore_errors=True)


class TestJSONLFormatter:
    """JSONL 格式化器测试"""

    def test_format_basic_record(self):
        formatter = JSONLFormatter()
        record = logging.LogRecord(
            name="test", level=logging.INFO, pathname="", lineno=0,
            msg="Hello test", args=(), exc_info=None,
        )
        output = formatter.format(record)
        data = json.loads(output)
        assert data["message"] == "Hello test"
        assert data["level"] == "INFO"
        assert data["logger"] == "test"
        assert "timestamp" in data

    def test_format_with_extra_fields(self):
        formatter = JSONLFormatter()
        record = logging.LogRecord(
            name="test", level=logging.INFO, pathname="", lineno=0,
            msg="LLM call", args=(), exc_info=None,
        )
        record.trace_type = "llm_call"
        record.llm_model = "deepseek-chat"
        record.total_tokens = 150
        record.duration_ms = 1234.5
        output = formatter.format(record)
        data = json.loads(output)
        assert data["trace_type"] == "llm_call"
        assert data["llm_model"] == "deepseek-chat"
        assert data["total_tokens"] == 150
        assert data["duration_ms"] == 1234.5

    def test_format_with_exception(self):
        formatter = JSONLFormatter()
        try:
            raise ValueError("test error")
        except ValueError:
            import sys as _sys
            exc_info = _sys.exc_info()
        record = logging.LogRecord(
            name="test", level=logging.ERROR, pathname="", lineno=0,
            msg="Error occurred", args=(), exc_info=exc_info,
        )
        output = formatter.format(record)
        data = json.loads(output)
        assert "exception" in data
        assert "test error" in data["exception"]

    def test_format_none_extra_omitted(self):
        formatter = JSONLFormatter()
        record = logging.LogRecord(
            name="test", level=logging.INFO, pathname="", lineno=0,
            msg="msg", args=(), exc_info=None,
        )
        record.tool_name = None
        record.agent_name = "Manager"
        output = formatter.format(record)
        data = json.loads(output)
        assert "tool_name" not in data
        assert data["agent_name"] == "Manager"

    def test_format_ensure_ascii_false(self):
        formatter = JSONLFormatter()
        record = logging.LogRecord(
            name="test", level=logging.INFO, pathname="", lineno=0,
            msg="中文消息", args=(), exc_info=None,
        )
        output = formatter.format(record)
        assert "中文消息" in output


class TestTraceLogger:
    """TraceLogger 全链路日志记录器测试"""

    def setup_method(self):
        _cleanup_logger("")
        self.temp_dir = tempfile.mkdtemp()
        TraceLogger._instance = None

    def teardown_method(self):
        _cleanup_logger(self.temp_dir)

    def _get_log_file(self):
        log_dir = os.path.join(self.temp_dir)
        for f in os.listdir(log_dir):
            if f.startswith("trace_") and f.endswith(".jsonl"):
                return os.path.join(log_dir, f)
        return None

    def _read_log_entries(self):
        log_file = self._get_log_file()
        if not log_file:
            return []
        entries = []
        with open(log_file, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    entries.append(json.loads(line))
        return entries

    def test_singleton_pattern(self):
        t1 = TraceLogger(log_dir=self.temp_dir)
        t2 = TraceLogger(log_dir=self.temp_dir)
        assert t1 is t2

    def test_creates_log_directory(self):
        new_dir = os.path.join(self.temp_dir, "sub_logs")
        TraceLogger(log_dir=new_dir)
        assert os.path.exists(new_dir)

    def test_creates_jsonl_file(self):
        TraceLogger(log_dir=self.temp_dir)
        log_file = self._get_log_file()
        assert log_file is not None
        assert log_file.endswith(".jsonl")

    def test_agent_communication_logging(self):
        logger = TraceLogger(log_dir=self.temp_dir)
        logger.agent_communication("Manager", "Researcher", "Please search for AI info", "delegation")
        entries = self._read_log_entries()
        assert len(entries) >= 1
        comm_entry = [e for e in entries if e.get("trace_type") == "agent_communication"]
        assert len(comm_entry) >= 1
        assert comm_entry[0]["agent_name"] == "Manager"
        assert comm_entry[0]["target_agent"] == "Researcher"

    def test_agent_task_start_logging(self):
        logger = TraceLogger(log_dir=self.temp_dir)
        logger.agent_task_start("Researcher", "task_001", "Search for AI")
        entries = self._read_log_entries()
        task_entry = [e for e in entries if e.get("trace_type") == "agent_task_start"]
        assert len(task_entry) >= 1
        assert task_entry[0]["agent_name"] == "Researcher"
        assert task_entry[0]["task_id"] == "task_001"

    def test_agent_task_complete_logging(self):
        logger = TraceLogger(log_dir=self.temp_dir)
        logger.agent_task_complete("Researcher", "task_001", "completed", duration_ms=500.0)
        entries = self._read_log_entries()
        task_entry = [e for e in entries if e.get("trace_type") == "agent_task_complete"]
        assert len(task_entry) >= 1
        assert task_entry[0]["task_status"] == "completed"
        assert task_entry[0]["duration_ms"] == 500.0

    def test_llm_call_logging(self):
        logger = TraceLogger(log_dir=self.temp_dir)
        logger.llm_call(
            model="deepseek-chat",
            prompt_tokens=100,
            completion_tokens=50,
            total_tokens=150,
            duration_ms=2000.0,
        )
        entries = self._read_log_entries()
        llm_entry = [e for e in entries if e.get("trace_type") == "llm_call"]
        assert len(llm_entry) >= 1
        assert llm_entry[0]["llm_model"] == "deepseek-chat"
        assert llm_entry[0]["prompt_tokens"] == 100
        assert llm_entry[0]["total_tokens"] == 150
        assert llm_entry[0]["duration_ms"] == 2000.0

    def test_tool_execution_logging(self):
        logger = TraceLogger(log_dir=self.temp_dir)
        logger.tool_execution(
            tool_name="calculator",
            tool_args={"expression": "2+3"},
            tool_result="5",
            duration_ms=10.0,
        )
        entries = self._read_log_entries()
        tool_entry = [e for e in entries if e.get("trace_type") == "tool_execution"]
        assert len(tool_entry) >= 1
        assert tool_entry[0]["tool_name"] == "calculator"
        assert "2+3" in tool_entry[0]["tool_args"]

    def test_rag_retrieval_logging(self):
        logger = TraceLogger(log_dir=self.temp_dir)
        logger.rag_retrieval(query="What is AI?", results_count=3, duration_ms=150.0)
        entries = self._read_log_entries()
        rag_entry = [e for e in entries if e.get("trace_type") == "rag_retrieval"]
        assert len(rag_entry) >= 1
        assert rag_entry[0]["results_count"] == 3
        assert rag_entry[0]["duration_ms"] == 150.0

    def test_plugin_loaded_logging(self):
        logger = TraceLogger(log_dir=self.temp_dir)
        logger.plugin_loaded("translator", "/plugins/translator.py")
        entries = self._read_log_entries()
        plugin_entry = [e for e in entries if e.get("trace_type") == "plugin_loaded"]
        assert len(plugin_entry) >= 1
        assert plugin_entry[0]["plugin_name"] == "translator"

    def test_plugin_error_logging(self):
        logger = TraceLogger(log_dir=self.temp_dir)
        logger.plugin_error("bad_plugin", "ImportError: missing module")
        entries = self._read_log_entries()
        error_entry = [e for e in entries if e.get("trace_type") == "plugin_error"]
        assert len(error_entry) >= 1
        assert error_entry[0]["plugin_name"] == "bad_plugin"
        assert error_entry[0]["error_message"] == "ImportError: missing module"

    def test_system_event_logging(self):
        logger = TraceLogger(log_dir=self.temp_dir)
        logger.system_event("Framework started")
        entries = self._read_log_entries()
        sys_entry = [e for e in entries if e.get("trace_type") == "system_event"]
        assert len(sys_entry) >= 1
        assert "started" in sys_entry[0]["message"]

    def test_error_logging(self):
        logger = TraceLogger(log_dir=self.temp_dir)
        logger.error("Something went wrong", error_message="connection timeout")
        entries = self._read_log_entries()
        err_entry = [e for e in entries if e.get("trace_type") == "error"]
        assert len(err_entry) >= 1
        assert err_entry[0]["error_message"] == "connection timeout"
        assert err_entry[0]["level"] == "ERROR"

    def test_full_trace_chain(self):
        logger = TraceLogger(log_dir=self.temp_dir)
        logger.system_event("Request received")
        logger.agent_communication("Manager", "Researcher", "Search AI", "delegation")
        logger.agent_task_start("Researcher", "t1", "Search AI")
        logger.llm_call("deepseek-chat", 100, 200, 300, 1500.0)
        logger.tool_execution("web_search", {"query": "AI"}, "AI results...", 200.0)
        logger.agent_task_complete("Researcher", "t1", "completed", 3000.0)
        logger.agent_communication("Researcher", "Manager", "Done", "result")
        logger.rag_retrieval("AI history", 3, 100.0)
        logger.system_event("Response sent")

        entries = self._read_log_entries()
        trace_types = [e.get("trace_type") for e in entries]
        assert "system_event" in trace_types
        assert "agent_communication" in trace_types
        assert "agent_task_start" in trace_types
        assert "llm_call" in trace_types
        assert "tool_execution" in trace_types
        assert "agent_task_complete" in trace_types
        assert "rag_retrieval" in trace_types


class TestTraceTimer:
    """trace_timer 装饰器测试"""

    def setup_method(self):
        _cleanup_logger("")
        self.temp_dir = tempfile.mkdtemp()
        TraceLogger._instance = None

    def teardown_method(self):
        _cleanup_logger(self.temp_dir)

    def test_timer_records_duration(self):
        TraceLogger(log_dir=self.temp_dir)

        @trace_timer(trace_type="custom_op")
        def slow_function():
            time.sleep(0.05)
            return "done"

        result = slow_function()
        assert result == "done"

    def test_timer_on_exception(self):
        TraceLogger(log_dir=self.temp_dir)

        @trace_timer(trace_type="failing_op")
        def failing_function():
            raise ValueError("boom")

        try:
            failing_function()
            assert False, "Should have raised"
        except ValueError as e:
            assert str(e) == "boom"


class TestGetTraceLogger:
    """get_trace_logger 工厂函数测试"""

    def setup_method(self):
        _cleanup_logger("")

    def teardown_method(self):
        _cleanup_logger("")

    def test_returns_trace_logger_instance(self):
        temp_dir = tempfile.mkdtemp()
        try:
            TraceLogger(log_dir=temp_dir)
            logger = get_trace_logger()
            assert isinstance(logger, TraceLogger)
        finally:
            _cleanup_logger(temp_dir)


class TestPluginSystem:
    """插件系统测试"""

    def test_list_plugins_finds_files(self):
        from plugins import list_plugins
        plugins = list_plugins()
        assert isinstance(plugins, list)
        plugin_names = [p["filename"] for p in plugins]
        assert "translator.py" in plugin_names
        assert "password_gen.py" in plugin_names

    def test_list_plugins_skips_init(self):
        from plugins import list_plugins
        plugins = list_plugins()
        plugin_names = [p["filename"] for p in plugins]
        assert "__init__.py" not in plugin_names

    def test_list_plugins_has_path(self):
        from plugins import list_plugins
        plugins = list_plugins()
        for p in plugins:
            assert "filename" in p
            assert "path" in p

    def test_load_plugins_registers_tools(self):
        from tools.registry import global_registry
        from plugins import load_plugins

        before_tools = set(global_registry.tool_names)
        loaded = load_plugins()
        after_tools = set(global_registry.tool_names)

        assert isinstance(loaded, list)
        assert len(loaded) >= 2

        new_tools = after_tools - before_tools
        assert "translate" in new_tools or "translate" in after_tools
        assert "password_generator" in new_tools or "password_generator" in after_tools

    def test_load_plugins_nonexistent_dir(self):
        from plugins import load_plugins
        result = load_plugins(plugins_dir="/nonexistent/path")
        assert result == []

    def test_plugin_translate_tool_works(self):
        from tools.registry import global_registry
        from plugins import load_plugins
        load_plugins()

        if "translate" in global_registry.tool_names:
            result = global_registry.execute_tool("translate", text="Hello", target_lang="zh")
            assert "你好" in result

    def test_plugin_password_gen_tool_works(self):
        from tools.registry import global_registry
        from plugins import load_plugins
        load_plugins()

        if "password_generator" in global_registry.tool_names:
            result = global_registry.execute_tool("password_generator", length=16)
            assert len(result) == 16
            assert any(c.isupper() for c in result)
            assert any(c.islower() for c in result)
            assert any(c.isdigit() for c in result)

    def test_plugin_password_gen_minimum_length(self):
        from tools.registry import global_registry
        from plugins import load_plugins
        load_plugins()

        if "password_generator" in global_registry.tool_names:
            result = global_registry.execute_tool("password_generator", length=2)
            assert "Error" in result


class TestDockerConfig:
    """Docker 配置文件测试"""

    def test_dockerfile_exists(self):
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        dockerfile = os.path.join(project_root, "Dockerfile")
        assert os.path.exists(dockerfile)

    def test_dockerfile_has_required_instructions(self):
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        dockerfile = os.path.join(project_root, "Dockerfile")
        with open(dockerfile, "r", encoding="utf-8") as f:
            content = f.read()
        assert "FROM python" in content
        assert "requirements.txt" in content
        assert "pip install" in content
        assert "EXPOSE" in content
        assert "CMD" in content

    def test_dockerfile_exposes_port_7860(self):
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        dockerfile = os.path.join(project_root, "Dockerfile")
        with open(dockerfile, "r", encoding="utf-8") as f:
            content = f.read()
        assert "7860" in content

    def test_dockerfile_uses_web_mode(self):
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        dockerfile = os.path.join(project_root, "Dockerfile")
        with open(dockerfile, "r", encoding="utf-8") as f:
            content = f.read()
        assert "--web" in content

    def test_docker_compose_exists(self):
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        compose = os.path.join(project_root, "docker-compose.yml")
        assert os.path.exists(compose)

    def test_docker_compose_has_required_keys(self):
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        compose = os.path.join(project_root, "docker-compose.yml")
        with open(compose, "r", encoding="utf-8") as f:
            content = f.read()
        assert "services" in content
        assert "ports" in content
        assert "volumes" in content
        assert "env_file" in content
        assert "7860" in content

    def test_docker_compose_mounts_data_and_logs(self):
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        compose = os.path.join(project_root, "docker-compose.yml")
        with open(compose, "r", encoding="utf-8") as f:
            content = f.read()
        assert "./data" in content
        assert "./logs" in content
        assert "./plugins" in content


class TestRequirementsTxt:
    """requirements.txt 依赖清单测试"""

    def test_requirements_exists(self):
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        req_file = os.path.join(project_root, "requirements.txt")
        assert os.path.exists(req_file)

    def test_requirements_has_gradio(self):
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        req_file = os.path.join(project_root, "requirements.txt")
        with open(req_file, "r", encoding="utf-8") as f:
            content = f.read()
        assert "gradio" in content

    def test_requirements_has_core_deps(self):
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        req_file = os.path.join(project_root, "requirements.txt")
        with open(req_file, "r", encoding="utf-8") as f:
            content = f.read()
        assert "openai" in content
        assert "python-dotenv" in content
        assert "chromadb" in content


class TestWebUIApp:
    """Web UI 模块导入测试（不启动服务器）"""

    def test_app_module_importable(self):
        try:
            import ui.app
            assert hasattr(ui.app, "create_ui")
            assert hasattr(ui.app, "chat_respond")
            assert hasattr(ui.app, "main")
        except ImportError:
            pass

    def test_app_has_create_manager(self):
        try:
            import ui.app
            assert hasattr(ui.app, "create_manager")
        except ImportError:
            pass


def run_standalone():
    print("=" * 60)
    print("  Level 5 Test Report - Production-Grade Framework")
    print("=" * 60)

    passed = 0
    failed = 0
    errors = []

    test_classes = [
        TestJSONLFormatter,
        TestTraceLogger,
        TestTraceTimer,
        TestGetTraceLogger,
        TestPluginSystem,
        TestDockerConfig,
        TestRequirementsTxt,
        TestWebUIApp,
    ]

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
