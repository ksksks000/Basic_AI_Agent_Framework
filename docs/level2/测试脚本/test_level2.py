"""
Level 2 测试脚本：Tool Calling Agent
测试范围：ToolRegistry / ToolDefinition / 内置工具 / ReActEngine / Agent
运行方式：python -m pytest tests/test_level2.py -v
         或 python docs/level2/测试脚本/test_level2.py（独立运行）
"""

import sys
import os
import pytest

project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, project_root)

from tools.registry import ToolRegistry, ToolDefinition, global_registry
from tools.builtins.time_tool import get_current_time
from tools.builtins.calculator import calculator
from tools.builtins.web_search import web_search


class TestToolDefinition:
    """ToolDefinition 工具定义测试"""

    def test_basic_tool_definition(self):
        def greet(name: str) -> str:
            return f"Hello, {name}!"

        td = ToolDefinition(greet, "greet", "Say hello")
        assert td.name == "greet"
        assert td.description == "Say hello"

    def test_parameter_schema_generation(self):
        def add(a: int, b: int) -> int:
            return a + b

        td = ToolDefinition(add, "add", "Add two numbers")
        params = td.parameters
        assert params["type"] == "object"
        assert "a" in params["properties"]
        assert "b" in params["properties"]
        assert params["properties"]["a"]["type"] == "integer"
        assert params["required"] == ["a", "b"]

    def test_parameter_schema_with_defaults(self):
        def greet(name: str, greeting: str = "Hello") -> str:
            return f"{greeting}, {name}!"

        td = ToolDefinition(greet, "greet", "Greet someone")
        params = td.parameters
        assert "default" in params["properties"]["greeting"]
        assert params["properties"]["greeting"]["default"] == "Hello"
        assert "greeting" not in params.get("required", [])

    def test_to_openai_format(self):
        def get_time() -> str:
            return "2024-01-01"

        td = ToolDefinition(get_time, "get_time", "Get current time")
        schema = td.to_openai_format()
        assert schema["type"] == "function"
        assert schema["function"]["name"] == "get_time"
        assert schema["function"]["description"] == "Get current time"
        assert "parameters" in schema["function"]

    def test_execute_success(self):
        def double(x: int) -> int:
            return x * 2

        td = ToolDefinition(double, "double", "Double a number")
        result = td.execute(x=5)
        assert result == "10"

    def test_execute_error_handling(self):
        def failing_tool():
            raise ValueError("Something went wrong")

        td = ToolDefinition(failing_tool, "failing", "Always fails")
        result = td.execute()
        assert "[Tool Error]" in result


class TestToolRegistry:
    """ToolRegistry 工具注册中心测试"""

    def setup_method(self):
        self.registry = ToolRegistry()

    def test_register_with_decorator(self):
        @self.registry.register(description="Test tool")
        def test_func(x: int) -> int:
            return x

        assert "test_func" in self.registry.tool_names
        assert self.registry.tool_count == 1

    def test_register_with_custom_name(self):
        @self.registry.register(name="custom_name", description="Custom")
        def original_func() -> str:
            return "ok"

        assert "custom_name" in self.registry.tool_names
        assert "original_func" not in self.registry.tool_names

    def test_register_function_manually(self):
        def my_tool(x: str) -> str:
            return x.upper()

        self.registry.register_function(my_tool, name="upper_tool", description="Uppercase")
        assert "upper_tool" in self.registry.tool_names

    def test_get_tool(self):
        @self.registry.register(description="Test")
        def find_me() -> str:
            return "found"

        tool = self.registry.get_tool("find_me")
        assert tool is not None
        assert tool.name == "find_me"

    def test_get_nonexistent_tool(self):
        assert self.registry.get_tool("nonexistent") is None

    def test_execute_tool(self):
        @self.registry.register(description="Echo")
        def echo(msg: str) -> str:
            return msg

        result = self.registry.execute_tool("echo", msg="hello")
        assert result == "hello"

    def test_execute_nonexistent_tool(self):
        result = self.registry.execute_tool("missing")
        assert "[Tool Error]" in result

    def test_get_all_tools_schema(self):
        @self.registry.register(description="Tool A")
        def tool_a() -> str:
            return "a"

        @self.registry.register(description="Tool B")
        def tool_b() -> str:
            return "b"

        schemas = self.registry.get_all_tools_schema()
        assert len(schemas) == 2
        assert all(s["type"] == "function" for s in schemas)

    def test_get_tools_description(self):
        @self.registry.register(description="Get time")
        def get_time() -> str:
            return "now"

        desc = self.registry.get_tools_description()
        assert "get_time" in desc
        assert "Get time" in desc

    def test_decorator_preserves_function(self):
        @self.registry.register(description="Test")
        def preserved(x: int) -> int:
            return x * 2

        assert preserved(5) == 10
        assert hasattr(preserved, "_tool_definition")


class TestBuiltinTools:
    """内置工具测试"""

    def test_get_current_time(self):
        result = get_current_time()
        assert len(result) > 0
        assert "-" in result
        assert ":" in result

    def test_get_current_time_custom_format(self):
        result = get_current_time(format="%Y")
        assert len(result) == 4
        assert result.isdigit()

    def test_calculator_addition(self):
        result = calculator(expression="2 + 3")
        assert result == "5"

    def test_calculator_multiplication(self):
        result = calculator(expression="6 * 7")
        assert result == "42"

    def test_calculator_complex_expression(self):
        result = calculator(expression="(10 + 5) * 3")
        assert result == "45"

    def test_calculator_division(self):
        result = calculator(expression="10 / 3")
        assert float(result) == pytest.approx(3.333, rel=0.01)

    def test_calculator_division_by_zero(self):
        result = calculator(expression="1 / 0")
        assert "[Error]" in result

    def test_calculator_invalid_chars(self):
        result = calculator(expression="import os")
        assert "[Error]" in result

    def test_web_search_with_match(self):
        result = web_search(query="AI")
        assert "人工智能" in result or "Artificial Intelligence" in result

    def test_web_search_python(self):
        result = web_search(query="Python")
        assert "Python" in result

    def test_web_search_no_match(self):
        result = web_search(query="xyznonexistent123")
        assert "未找到" in result or "not found" in result.lower() or "xyznonexistent123" in result


class TestGlobalRegistry:
    """全局注册中心测试"""

    def test_global_registry_has_builtin_tools(self):
        assert "get_current_time" in global_registry.tool_names
        assert "calculator" in global_registry.tool_names
        assert "web_search" in global_registry.tool_names

    def test_global_registry_tool_count(self):
        assert global_registry.tool_count >= 3


def run_standalone():
    """独立运行测试（不依赖 pytest）"""
    print("=" * 60)
    print("  Level 2 Test Report - Tool Calling Agent")
    print("=" * 60)

    passed = 0
    failed = 0
    errors = []

    test_classes = [TestToolDefinition, TestToolRegistry, TestBuiltinTools, TestGlobalRegistry]
    for test_class in test_classes:
        instance = test_class()
        methods = [m for m in dir(instance) if m.startswith("test_")]
        for method_name in methods:
            if method_name == "setup_method":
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
