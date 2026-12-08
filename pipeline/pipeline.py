"""
流水线编排模块：支持顺序/并行/条件分支的流水线编排，
定义 PipelineStep，实现数据在步骤间传递、错误处理与回滚、流水线执行监控。
"""

import time
import logging
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable
from abc import ABC, abstractmethod

logger = logging.getLogger(__name__)


class StepStatus(Enum):
    """步骤执行状态"""
    PENDING = "pending"
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"
    SKIPPED = "skipped"
    ROLLED_BACK = "rolled_back"


class StepType(Enum):
    """步骤类型"""
    SEQUENTIAL = "sequential"   # 顺序执行
    PARALLEL = "parallel"       # 并行执行
    CONDITIONAL = "conditional" # 条件分支


@dataclass
class PipelineStep:
    """
    流水线步骤定义。

    Attributes:
        name: 步骤名称（在流水线内唯一）
        processor: 处理函数，接收上一步的输出作为输入，返回本步骤的输出
        step_type: 步骤类型（顺序/并行/条件分支）
        condition: 条件判断函数（仅 CONDITIONAL 类型使用），返回 True 时执行
        rollback: 回滚函数，在后续步骤失败时调用以撤销本步骤的副作用
        timeout: 步骤超时时间（秒），0 表示不限制
        retry_count: 失败重试次数
        retry_delay: 重试间隔（秒）
        metadata: 步骤元数据
    """
    name: str
    processor: Callable[[Any], Any]
    step_type: StepType = StepType.SEQUENTIAL
    condition: Callable[[Any], bool] | None = None
    rollback: Callable[[Any], Any] | None = None
    timeout: float = 0.0
    retry_count: int = 0
    retry_delay: float = 1.0
    metadata: dict = field(default_factory=dict)

    # 运行时状态（不由用户设置）
    _status: StepStatus = field(default=StepStatus.PENDING, init=False, repr=False)
    _output: Any = field(default=None, init=False, repr=False)
    _error: str | None = field(default=None, init=False, repr=False)
    _execution_time: float = field(default=0.0, init=False, repr=False)

    @property
    def status(self) -> StepStatus:
        return self._status

    @property
    def output(self) -> Any:
        return self._output

    @property
    def error(self) -> str | None:
        return self._error

    @property
    def execution_time(self) -> float:
        return self._execution_time


@dataclass
class PipelineResult:
    """
    流水线执行结果。

    Attributes:
        success: 整体是否成功
        output: 最终步骤的输出
        step_results: 各步骤的结果字典 {step_name: output}
        step_statuses: 各步骤的状态字典 {step_name: StepStatus}
        errors: 错误信息列表
        total_time: 总执行时间
        failed_step: 失败的步骤名称（若存在）
    """
    success: bool
    output: Any = None
    step_results: dict = field(default_factory=dict)
    step_statuses: dict = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    total_time: float = 0.0
    failed_step: str | None = None

    def __str__(self) -> str:
        status = "✓ 成功" if self.success else "✗ 失败"
        parts = [f"[PipelineResult] {status} | 总耗时: {self.total_time:.3f}s"]
        if self.failed_step:
            parts.append(f"| 失败步骤: {self.failed_step}")
        parts.append(f"| 步骤数: {len(self.step_results)}")
        return " ".join(parts)


class Pipeline:
    """
    流水线编排器，支持顺序/并行/条件分支执行。

    功能：
    - 顺序执行：步骤按添加顺序依次执行
    - 并行执行：多个步骤同时执行，等待所有步骤完成
    - 条件分支：根据条件判断是否执行步骤
    - 数据传递：上一步的输出自动作为下一步的输入
    - 错误处理：步骤失败时可选择中止或继续
    - 回滚机制：失败时自动调用已完成步骤的回滚函数
    - 执行监控：记录每个步骤的状态、耗时和输出
    """

    def __init__(
        self,
        name: str = "default",
        max_workers: int = 4,
        stop_on_error: bool = True,
        enable_rollback: bool = True,
    ):
        """
        初始化流水线。

        Args:
            name: 流水线名称
            max_workers: 并行执行时的最大线程数
            stop_on_error: 步骤失败时是否中止后续步骤
            enable_rollback: 失败时是否自动回滚已完成步骤
        """
        self.name = name
        self.max_workers = max_workers
        self.stop_on_error = stop_on_error
        self.enable_rollback = enable_rollback

        self._steps: list[PipelineStep] = []
        self._step_map: dict[str, PipelineStep] = {}
        self._execution_log: list[dict] = []

    def add_step(
        self,
        name: str,
        processor: Callable[[Any], Any],
        step_type: StepType = StepType.SEQUENTIAL,
        condition: Callable[[Any], bool] | None = None,
        rollback: Callable[[Any], Any] | None = None,
        timeout: float = 0.0,
        retry_count: int = 0,
        retry_delay: float = 1.0,
        metadata: dict | None = None,
    ) -> "Pipeline":
        """
        添加步骤到流水线。

        Args:
            name: 步骤名称
            processor: 处理函数
            step_type: 步骤类型
            condition: 条件判断函数
            rollback: 回滚函数
            timeout: 超时时间
            retry_count: 重试次数
            retry_delay: 重试间隔
            metadata: 元数据

        Returns:
            self（支持链式调用）

        Raises:
            ValueError: 步骤名称重复时抛出
        """
        if name in self._step_map:
            raise ValueError(f"步骤名称 '{name}' 已存在")

        step = PipelineStep(
            name=name,
            processor=processor,
            step_type=step_type,
            condition=condition,
            rollback=rollback,
            timeout=timeout,
            retry_count=retry_count,
            retry_delay=retry_delay,
            metadata=metadata or {},
        )

        self._steps.append(step)
        self._step_map[name] = step
        return self

    def add_parallel_steps(self, steps: list[tuple[str, Callable[[Any], Any]]]) -> "Pipeline":
        """
        批量添加并行步骤。

        Args:
            steps: 步骤列表，每个元素为 (name, processor) 元组

        Returns:
            self（支持链式调用）
        """
        for name, processor in steps:
            self.add_step(name=name, processor=processor, step_type=StepType.PARALLEL)
        return self

    def execute(self, initial_input: Any = None) -> PipelineResult:
        """
        执行流水线。

        执行流程：
        1. 按步骤顺序依次执行
        2. 遇到并行步骤时，将所有连续的并行步骤一起执行
        3. 条件步骤根据条件判断是否执行
        4. 步骤失败时根据配置决定是否中止
        5. 中止时自动回滚已完成步骤

        Args:
            initial_input: 初始输入数据

        Returns:
            PipelineResult 流水线执行结果
        """
        start_time = time.time()
        result = PipelineResult(success=True)
        current_input = initial_input
        completed_steps: list[PipelineStep] = []

        # 重置所有步骤状态
        for step in self._steps:
            step._status = StepStatus.PENDING
            step._output = None
            step._error = None
            step._execution_time = 0.0

        i = 0
        while i < len(self._steps):
            step = self._steps[i]

            # 收集连续的并行步骤
            if step.step_type == StepType.PARALLEL:
                parallel_group = []
                while i < len(self._steps) and self._steps[i].step_type == StepType.PARALLEL:
                    parallel_group.append(self._steps[i])
                    i += 1

                # 并行执行
                parallel_result = self._execute_parallel(parallel_group, current_input, result)
                if parallel_result is None:
                    # 并行执行中有步骤失败且 stop_on_error
                    if self.stop_on_error:
                        self._rollback(completed_steps, result)
                        result.success = False
                        result.total_time = time.time() - start_time
                        return result
                else:
                    current_input = parallel_result
                    completed_steps.extend(parallel_group)
                continue

            # 条件步骤
            if step.step_type == StepType.CONDITIONAL:
                if step.condition and not step.condition(current_input):
                    step._status = StepStatus.SKIPPED
                    result.step_results[step.name] = None
                    result.step_statuses[step.name] = StepStatus.SKIPPED
                    self._log_step(step, "跳过（条件不满足）")
                    i += 1
                    continue

            # 顺序执行单个步骤
            step_result = self._execute_step(step, current_input)
            result.step_results[step.name] = step._output
            result.step_statuses[step.name] = step._status

            if step._status == StepStatus.SUCCESS:
                current_input = step._output
                completed_steps.append(step)
            elif step._status == StepStatus.FAILED:
                result.errors.append(f"步骤 '{step.name}' 失败: {step._error}")
                result.failed_step = step.name
                result.success = False
                if self.stop_on_error:
                    self._rollback(completed_steps, result)
                    result.total_time = time.time() - start_time
                    return result

            i += 1

        result.output = current_input
        result.total_time = time.time() - start_time
        return result

    def _execute_step(self, step: PipelineStep, input_data: Any) -> PipelineStep:
        """
        执行单个步骤，支持重试和超时。

        Args:
            step: 待执行的步骤
            input_data: 输入数据

        Returns:
            执行后的步骤对象
        """
        step._status = StepStatus.RUNNING
        self._log_step(step, "开始执行")

        last_error = None
        for attempt in range(1, step.retry_count + 2):  # retry_count + 1 为首次执行
            step_start = time.time()
            try:
                if step.timeout > 0:
                    # 带超时的执行
                    result_holder = {"output": None, "error": None}

                    def _run():
                        try:
                            result_holder["output"] = step.processor(input_data)
                        except Exception as e:
                            result_holder["error"] = str(e)

                    worker = threading.Thread(target=_run, daemon=True)
                    worker.start()
                    worker.join(timeout=step.timeout)

                    if worker.is_alive():
                        step._status = StepStatus.FAILED
                        step._error = f"步骤超时（超过 {step.timeout} 秒）"
                        self._log_step(step, f"超时 (尝试 {attempt}/{step.retry_count + 1})")
                        if attempt <= step.retry_count:
                            time.sleep(step.retry_delay)
                            continue
                        return step

                    if result_holder["error"]:
                        raise RuntimeError(result_holder["error"])
                    output = result_holder["output"]
                else:
                    output = step.processor(input_data)

                step._status = StepStatus.SUCCESS
                step._output = output
                step._execution_time = time.time() - step_start
                self._log_step(step, f"执行成功 (耗时 {step._execution_time:.3f}s)")
                return step

            except Exception as e:
                last_error = str(e)
                step._execution_time = time.time() - step_start
                self._log_step(step, f"执行失败 (尝试 {attempt}/{step.retry_count + 1}): {e}")
                if attempt <= step.retry_count:
                    time.sleep(step.retry_delay)

        step._status = StepStatus.FAILED
        step._error = last_error
        return step

    def _execute_parallel(
        self, steps: list[PipelineStep], input_data: Any, result: PipelineResult
    ) -> Any | None:
        """
        并行执行一组步骤。

        Args:
            steps: 待并行执行的步骤列表
            input_data: 输入数据（所有并行步骤共享同一输入）
            result: 流水线结果对象（用于记录步骤状态）

        Returns:
            合并后的输出字典 {step_name: output}，失败时返回 None
        """
        self._log(f"并行执行 {len(steps)} 个步骤: {[s.name for s in steps]}")
        combined_output = {}
        has_failure = False

        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            future_to_step = {}
            for step in steps:
                step._status = StepStatus.RUNNING
                future = executor.submit(self._execute_step, step, input_data)
                future_to_step[future] = step

            for future in as_completed(future_to_step):
                step = future_to_step[future]
                result.step_results[step.name] = step._output
                result.step_statuses[step.name] = step._status

                if step._status == StepStatus.SUCCESS:
                    combined_output[step.name] = step._output
                else:
                    has_failure = True
                    result.errors.append(f"步骤 '{step.name}' 失败: {step._error}")
                    result.failed_step = step.name
                    result.success = False

        if has_failure and self.stop_on_error:
            return None

        return combined_output

    def _rollback(self, completed_steps: list[PipelineStep], result: PipelineResult):
        """
        回滚已完成的步骤。

        按完成顺序的逆序依次调用每个步骤的回滚函数。

        Args:
            completed_steps: 已完成的步骤列表
            result: 流水线结果对象
        """
        if not self.enable_rollback:
            return

        self._log("开始回滚...")
        for step in reversed(completed_steps):
            if step.rollback is not None:
                try:
                    step.rollback(step._output)
                    step._status = StepStatus.ROLLED_BACK
                    result.step_statuses[step.name] = StepStatus.ROLLED_BACK
                    self._log_step(step, "回滚成功")
                except Exception as e:
                    self._log_step(step, f"回滚失败: {e}")

    def _log(self, message: str):
        """记录流水线日志"""
        log_entry = {
            "pipeline": self.name,
            "message": message,
            "timestamp": time.time(),
        }
        self._execution_log.append(log_entry)
        logger.info(f"[Pipeline:{self.name}] {message}")

    def _log_step(self, step: PipelineStep, message: str):
        """记录步骤日志"""
        self._log(f"步骤 '{step.name}': {message}")

    @property
    def steps(self) -> list[PipelineStep]:
        """获取所有步骤"""
        return list(self._steps)

    @property
    def execution_log(self) -> list[dict]:
        """获取执行日志"""
        return list(self._execution_log)

    def get_step(self, name: str) -> PipelineStep | None:
        """按名称获取步骤"""
        return self._step_map.get(name)

    def remove_step(self, name: str) -> bool:
        """
        移除指定步骤。

        Args:
            name: 步骤名称

        Returns:
            是否成功移除
        """
        if name not in self._step_map:
            return False
        step = self._step_map.pop(name)
        self._steps.remove(step)
        return True

    def clear(self):
        """清空所有步骤"""
        self._steps.clear()
        self._step_map.clear()
        self._execution_log.clear()

    def describe(self) -> str:
        """
        生成流水线的文本描述。

        Returns:
            流水线描述字符串
        """
        lines = [f"流水线: {self.name}", f"步骤数: {len(self._steps)}", "步骤列表:"]
        for i, step in enumerate(self._steps, 1):
            type_str = step.step_type.value
            cond_str = " [条件]" if step.step_type == StepType.CONDITIONAL else ""
            rollback_str = " [可回滚]" if step.rollback else ""
            lines.append(f"  {i}. {step.name} ({type_str}){cond_str}{rollback_str}")
        return "\n".join(lines)
