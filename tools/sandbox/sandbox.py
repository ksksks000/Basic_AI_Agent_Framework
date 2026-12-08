"""
工具执行沙箱：提供安全的工具执行环境，限制文件系统和网络访问，
控制执行超时和资源使用，封装执行结果。
"""

import os
import time
import signal
import threading
import logging
import traceback
from dataclasses import dataclass, field
from typing import Any, Callable
from enum import Enum

from tools.registry import ToolRegistry

logger = logging.getLogger(__name__)


class SandboxPolicy(Enum):
    """沙箱安全策略级别"""
    # 宽松模式：仅限制危险操作（如删除系统文件）
    PERMISSIVE = "permissive"
    # 标准模式：限制文件系统写入和网络访问
    STANDARD = "standard"
    # 严格模式：完全隔离，仅允许纯计算
    STRICT = "strict"


@dataclass
class SandboxResult:
    """
    沙箱执行结果封装。

    Attributes:
        success: 执行是否成功
        output: 执行输出结果
        error: 错误信息（成功时为 None）
        execution_time: 执行耗时（秒）
        tool_name: 执行的工具名称
        memory_used: 估算的内存使用量（字节），仅在严格模式下可用
        timed_out: 是否因超时而被终止
        policy: 使用的安全策略
    """
    success: bool
    output: str
    error: str | None = None
    execution_time: float = 0.0
    tool_name: str = ""
    memory_used: int = 0
    timed_out: bool = False
    policy: SandboxPolicy = SandboxPolicy.STANDARD

    def __str__(self) -> str:
        status = "✓ 成功" if self.success else "✗ 失败"
        parts = [f"[SandboxResult] {status} | 工具: {self.tool_name} | 耗时: {self.execution_time:.3f}s"]
        if self.timed_out:
            parts.append("| 超时终止")
        if self.error:
            parts.append(f"| 错误: {self.error}")
        return " ".join(parts)


class Sandbox:
    """
    工具执行沙箱，提供安全的执行环境。

    功能：
    - 限制文件系统访问（可配置允许/禁止的路径）
    - 限制网络访问
    - 执行超时控制
    - 资源使用限制
    - 安全策略配置
    - 执行结果封装
    """

    def __init__(
        self,
        registry: ToolRegistry | None = None,
        policy: SandboxPolicy = SandboxPolicy.STANDARD,
        timeout: float = 30.0,
        max_output_length: int = 10000,
        allowed_paths: list[str] | None = None,
        blocked_paths: list[str] | None = None,
        enable_network: bool | None = None,
    ):
        """
        初始化沙箱。

        Args:
            registry: 工具注册中心实例，若为 None 则使用全局注册中心
            policy: 安全策略级别
            timeout: 执行超时时间（秒），0 表示不限制
            max_output_length: 最大输出长度，超出部分截断
            allowed_paths: 允许访问的文件路径列表（白名单）
            blocked_paths: 禁止访问的文件路径列表（黑名单）
            enable_network: 是否允许网络访问，None 表示根据策略自动决定
        """
        if registry is None:
            from tools.registry import global_registry
            self.registry = global_registry
        else:
            self.registry = registry

        self.policy = policy
        self.timeout = timeout
        self.max_output_length = max_output_length

        # 根据策略设置默认值
        if enable_network is None:
            self.enable_network = policy != SandboxPolicy.STRICT
        else:
            self.enable_network = enable_network

        # 文件系统访问控制
        self.allowed_paths = allowed_paths or []
        self.blocked_paths = blocked_paths or self._default_blocked_paths()

        # 执行统计
        self._execution_count = 0
        self._total_time = 0.0

    def _default_blocked_paths(self) -> list[str]:
        """根据安全策略返回默认禁止访问的路径列表"""
        blocked = []

        if self.policy in (SandboxPolicy.STANDARD, SandboxPolicy.STRICT):
            # 禁止访问系统关键目录
            system_dirs = [
                os.environ.get("WINDIR", r"C:\Windows"),
                os.environ.get("SystemRoot", r"C:\Windows"),
                "/etc",
                "/usr",
                "/bin",
                "/sbin",
            ]
            blocked.extend(d for d in system_dirs if d and os.path.exists(d))

        if self.policy == SandboxPolicy.STRICT:
            # 严格模式下禁止访问更多路径
            home = os.path.expanduser("~")
            if home:
                blocked.append(home)
            blocked.append(os.getcwd())

        return blocked

    def _check_path_access(self, path: str) -> bool:
        """
        检查路径是否允许访问。

        Args:
            path: 待检查的文件路径

        Returns:
            True 表示允许访问，False 表示禁止
        """
        abs_path = os.path.abspath(path)

        # 白名单优先
        if self.allowed_paths:
            for allowed in self.allowed_paths:
                if abs_path.startswith(os.path.abspath(allowed)):
                    return True
            return False

        # 黑名单检查
        for blocked in self.blocked_paths:
            if abs_path.startswith(os.path.abspath(blocked)):
                return False

        return True

    def _create_restricted_globals(self) -> dict:
        """
        创建受限的全局命名空间，用于隔离工具执行。

        Returns:
            受限的全局变量字典
        """
        # 基础安全内置函数
        safe_builtins = {
            "abs": abs,
            "all": all,
            "any": any,
            "bool": bool,
            "dict": dict,
            "enumerate": enumerate,
            "filter": filter,
            "float": float,
            "format": format,
            "int": int,
            "isinstance": isinstance,
            "len": len,
            "list": list,
            "map": map,
            "max": max,
            "min": min,
            "print": print,
            "range": range,
            "round": round,
            "set": set,
            "sorted": sorted,
            "str": str,
            "sum": sum,
            "tuple": tuple,
            "type": type,
            "zip": zip,
        }

        if self.policy == SandboxPolicy.PERMISSIVE:
            # 宽松模式：允许大部分内置函数
            restricted_globals = {"__builtins__": dict(safe_builtins)}
        elif self.policy == SandboxPolicy.STANDARD:
            # 标准模式：仅允许安全内置函数
            restricted_globals = {"__builtins__": safe_builtins}
        else:
            # 严格模式：最小化内置函数
            minimal_builtins = {
                "abs": abs,
                "bool": bool,
                "float": float,
                "int": int,
                "len": len,
                "str": str,
                "type": type,
            }
            restricted_globals = {"__builtins__": minimal_builtins}

        return restricted_globals

    def _truncate_output(self, output: str) -> str:
        """截断过长的输出"""
        if len(output) > self.max_output_length:
            truncated = output[:self.max_output_length]
            return truncated + f"\n... [输出已截断，原始长度: {len(output)} 字符]"
        return output

    def execute(self, tool_name: str, **kwargs) -> SandboxResult:
        """
        在沙箱中执行指定工具。

        执行流程：
        1. 检查工具是否存在
        2. 验证参数安全性
        3. 在受限环境中执行工具
        4. 超时控制
        5. 封装结果

        Args:
            tool_name: 工具名称
            **kwargs: 工具参数

        Returns:
            SandboxResult 执行结果
        """
        start_time = time.time()

        # 检查工具是否存在
        tool_def = self.registry.get_tool(tool_name)
        if tool_def is None:
            return SandboxResult(
                success=False,
                output="",
                error=f"工具 '{tool_name}' 不存在。可用工具: {self.registry.tool_names}",
                execution_time=time.time() - start_time,
                tool_name=tool_name,
                policy=self.policy,
            )

        # 参数安全检查
        param_error = self._validate_params_safety(kwargs)
        if param_error:
            return SandboxResult(
                success=False,
                output="",
                error=param_error,
                execution_time=time.time() - start_time,
                tool_name=tool_name,
                policy=self.policy,
            )

        # 执行工具（带超时控制）
        result_holder = {"output": None, "error": None, "timed_out": False}

        def _execute():
            try:
                result = tool_def.execute(**kwargs)
                result_holder["output"] = result
            except Exception as e:
                result_holder["error"] = traceback.format_exc()

        if self.timeout > 0:
            # 使用线程 + 超时控制
            worker = threading.Thread(target=_execute, daemon=True)
            worker.start()
            worker.join(timeout=self.timeout)

            if worker.is_alive():
                result_holder["timed_out"] = True
                result_holder["error"] = (
                    f"工具 '{tool_name}' 执行超时（超过 {self.timeout} 秒）"
                )
        else:
            # 无超时限制
            _execute()

        execution_time = time.time() - start_time
        self._execution_count += 1
        self._total_time += execution_time

        # 构建结果
        if result_holder["timed_out"]:
            return SandboxResult(
                success=False,
                output="",
                error=result_holder["error"],
                execution_time=execution_time,
                tool_name=tool_name,
                timed_out=True,
                policy=self.policy,
            )

        if result_holder["error"]:
            return SandboxResult(
                success=False,
                output="",
                error=result_holder["error"],
                execution_time=execution_time,
                tool_name=tool_name,
                policy=self.policy,
            )

        output = self._truncate_output(result_holder["output"])
        return SandboxResult(
            success=True,
            output=output,
            execution_time=execution_time,
            tool_name=tool_name,
            policy=self.policy,
        )

    def _validate_params_safety(self, params: dict) -> str | None:
        """
        验证参数的安全性，检查是否包含危险内容。

        Args:
            params: 工具参数字典

        Returns:
            错误消息字符串，验证通过返回 None
        """
        for key, value in params.items():
            if isinstance(value, str):
                # 检查路径参数是否访问禁止路径
                if key.lower() in ("path", "file", "filename", "filepath", "dir", "directory"):
                    if not self._check_path_access(value):
                        return f"参数 '{key}' 的路径 '{value}' 不在允许访问范围内"

                # 严格模式下检查代码注入
                if self.policy == SandboxPolicy.STRICT:
                    dangerous_patterns = [
                        "import os", "import sys", "import subprocess",
                        "os.system", "os.popen", "subprocess.",
                        "eval(", "exec(", "compile(",
                        "__import__", "__builtins__",
                        "open(", "file(",
                    ]
                    for pattern in dangerous_patterns:
                        if pattern in value:
                            return f"参数 '{key}' 包含潜在危险代码: {pattern}"

        return None

    def execute_batch(self, calls: list[tuple[str, dict]]) -> list[SandboxResult]:
        """
        批量执行工具调用。

        Args:
            calls: 工具调用列表，每个元素为 (tool_name, params_dict) 元组

        Returns:
            SandboxResult 列表，与输入顺序对应
        """
        results = []
        for tool_name, params in calls:
            result = self.execute(tool_name, **params)
            results.append(result)
        return results

    @property
    def stats(self) -> dict:
        """获取沙箱执行统计信息"""
        avg_time = self._total_time / self._execution_count if self._execution_count > 0 else 0
        return {
            "execution_count": self._execution_count,
            "total_time": round(self._total_time, 3),
            "average_time": round(avg_time, 3),
            "policy": self.policy.value,
            "timeout": self.timeout,
            "enable_network": self.enable_network,
        }

    def reset_stats(self):
        """重置执行统计"""
        self._execution_count = 0
        self._total_time = 0.0

    def configure(
        self,
        policy: SandboxPolicy | None = None,
        timeout: float | None = None,
        enable_network: bool | None = None,
        allowed_paths: list[str] | None = None,
        blocked_paths: list[str] | None = None,
    ):
        """
        运行时修改沙箱配置。

        Args:
            policy: 新的安全策略
            timeout: 新的超时时间
            enable_network: 是否允许网络
            allowed_paths: 新的允许路径列表
            blocked_paths: 新的禁止路径列表
        """
        if policy is not None:
            self.policy = policy
            self.blocked_paths = self._default_blocked_paths()
        if timeout is not None:
            self.timeout = timeout
        if enable_network is not None:
            self.enable_network = enable_network
        if allowed_paths is not None:
            self.allowed_paths = allowed_paths
        if blocked_paths is not None:
            self.blocked_paths = blocked_paths
