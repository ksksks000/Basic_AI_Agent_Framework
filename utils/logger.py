"""
生产级日志模块：全链路 Trace 记录。
记录范围：
  - Agent 间通信（Manager→Researcher, Researcher→Writer 等）
  - LLM API 调用（Token 消耗、耗时、模型信息）
  - 工具执行（工具名、参数、结果、耗时）
  - RAG 检索（查询、检索结果数、耗时）
  - 插件生命周期（加载、注册、卸载）
  - 系统操作（启动、关闭、错误）
输出格式：
  - 控制台：彩色格式化文本
  - 文件：JSONL 格式（每行一条 JSON 记录），便于后续分析
日志文件位置：logs/trace_{date}.jsonl
"""

import logging
import json
import time
import functools
from datetime import datetime
from pathlib import Path
from typing import Any, Optional


LOG_DIR = Path(__file__).resolve().parent.parent / "logs"


class JSONLFormatter(logging.Formatter):
    """
    JSONL 格式化器，将日志记录转为单行 JSON。
    便于 ELK / Splunk 等日志系统采集和分析。
    """

    def format(self, record: logging.LogRecord) -> str:
        log_entry = {
            "timestamp": datetime.fromtimestamp(record.created).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }

        extra_fields = [
            "trace_type", "agent_name", "target_agent", "tool_name",
            "tool_args", "tool_result", "llm_model", "prompt_tokens",
            "completion_tokens", "total_tokens", "duration_ms",
            "query", "results_count", "plugin_name", "plugin_path",
            "task_id", "task_status", "error_message",
        ]

        for field in extra_fields:
            value = getattr(record, field, None)
            if value is not None:
                log_entry[field] = value

        if record.exc_info and record.exc_info[1]:
            log_entry["exception"] = str(record.exc_info[1])

        return json.dumps(log_entry, ensure_ascii=False, default=str)


class TraceLogger:
    """
    全链路 Trace 日志记录器。
    提供多种语义化日志方法，每种方法记录特定类型的 Trace 事件。
    同时输出到控制台（可读格式）和 JSONL 文件（机器可读格式）。
    """

    _instance = None

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self, log_dir: str = None, console_level: int = logging.INFO):
        if hasattr(self, "_initialized"):
            return
        self._initialized = True

        self.log_dir = Path(log_dir) if log_dir else LOG_DIR
        self.log_dir.mkdir(parents=True, exist_ok=True)

        self.logger = logging.getLogger("ai_agent_framework")
        self.logger.setLevel(logging.DEBUG)
        self.logger.handlers = []

        self._setup_console_handler(console_level)
        self._setup_file_handler()

    def _setup_console_handler(self, level: int):
        handler = logging.StreamHandler()
        handler.setLevel(level)
        fmt = "%(asctime)s [%(levelname)s] %(name)s - %(message)s"
        handler.setFormatter(logging.Formatter(fmt, datefmt="%H:%M:%S"))
        self.logger.addHandler(handler)

    def _setup_file_handler(self):
        today = datetime.now().strftime("%Y%m%d")
        log_file = self.log_dir / f"trace_{today}.jsonl"
        handler = logging.FileHandler(str(log_file), encoding="utf-8")
        handler.setLevel(logging.DEBUG)
        handler.setFormatter(JSONLFormatter())
        self.logger.addHandler(handler)

    def _log(self, level: int, msg: str, **kwargs):
        extra = {}
        for k, v in kwargs.items():
            if v is not None:
                extra[k] = v
        self.logger.log(level, msg, extra=extra)

    # ── Agent 通信日志 ──

    def agent_communication(
        self, sender: str, target: str, content: str, msg_type: str = "info"
    ):
        """记录 Agent 间的通信"""
        self._log(
            logging.INFO,
            f"[Agent Comm] {sender} -> {target} ({msg_type}): {content[:100]}",
            trace_type="agent_communication",
            agent_name=sender,
            target_agent=target,
        )

    def agent_task_start(self, agent_name: str, task_id: str, description: str):
        """记录 Agent 开始执行任务"""
        self._log(
            logging.INFO,
            f"[Task Start] {agent_name} starting task {task_id}: {description[:80]}",
            trace_type="agent_task_start",
            agent_name=agent_name,
            task_id=task_id,
        )

    def agent_task_complete(
        self, agent_name: str, task_id: str, status: str, duration_ms: float = None
    ):
        """记录 Agent 完成任务"""
        self._log(
            logging.INFO,
            f"[Task Done] {agent_name} task {task_id} -> {status}",
            trace_type="agent_task_complete",
            agent_name=agent_name,
            task_id=task_id,
            task_status=status,
            duration_ms=duration_ms,
        )

    # ── LLM 调用日志 ──

    def llm_call(
        self,
        model: str,
        prompt_tokens: int = None,
        completion_tokens: int = None,
        total_tokens: int = None,
        duration_ms: float = None,
    ):
        """记录 LLM API 调用"""
        token_info = ""
        if total_tokens:
            token_info = f" (tokens: {total_tokens})"
        self._log(
            logging.INFO,
            f"[LLM Call] model={model}{token_info} duration={duration_ms:.0f}ms" if duration_ms else f"[LLM Call] model={model}{token_info}",
            trace_type="llm_call",
            llm_model=model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            duration_ms=duration_ms,
        )

    # ── 工具执行日志 ──

    def tool_execution(
        self,
        tool_name: str,
        tool_args: dict = None,
        tool_result: str = None,
        duration_ms: float = None,
    ):
        """记录工具执行"""
        result_preview = (tool_result or "")[:80]
        self._log(
            logging.INFO,
            f"[Tool] {tool_name}({tool_args}) -> {result_preview}... ({duration_ms:.0f}ms)" if duration_ms else f"[Tool] {tool_name}({tool_args}) -> {result_preview}...",
            trace_type="tool_execution",
            tool_name=tool_name,
            tool_args=json.dumps(tool_args, ensure_ascii=False) if tool_args else None,
            tool_result=result_preview,
            duration_ms=duration_ms,
        )

    # ── RAG 检索日志 ──

    def rag_retrieval(
        self, query: str, results_count: int = 0, duration_ms: float = None
    ):
        """记录 RAG 检索"""
        self._log(
            logging.INFO,
            f"[RAG] query='{query[:50]}' -> {results_count} results ({duration_ms:.0f}ms)" if duration_ms else f"[RAG] query='{query[:50]}' -> {results_count} results",
            trace_type="rag_retrieval",
            query=query[:200],
            results_count=results_count,
            duration_ms=duration_ms,
        )

    # ── 插件生命周期日志 ──

    def plugin_loaded(self, plugin_name: str, plugin_path: str):
        """记录插件加载"""
        self._log(
            logging.INFO,
            f"[Plugin] Loaded: {plugin_name} from {plugin_path}",
            trace_type="plugin_loaded",
            plugin_name=plugin_name,
            plugin_path=plugin_path,
        )

    def plugin_error(self, plugin_name: str, error: str):
        """记录插件错误"""
        self._log(
            logging.ERROR,
            f"[Plugin] Error in {plugin_name}: {error}",
            trace_type="plugin_error",
            plugin_name=plugin_name,
            error_message=error,
        )

    # ── 系统操作日志 ──

    def system_event(self, event: str, **details):
        """记录系统级事件"""
        self._log(logging.INFO, f"[System] {event}", trace_type="system_event", **details)

    def close(self):
        """优雅关闭日志器，释放文件句柄"""
        for handler in self.logger.handlers[:]:
            handler.close()
            self.logger.removeHandler(handler)
        TraceLogger._instance = None

    def error(self, message: str, **kwargs):
        """记录错误"""
        self._log(logging.ERROR, f"[Error] {message}", trace_type="error", **kwargs)


def trace_timer(trace_type: str = "function"):
    """
    装饰器：自动记录函数执行耗时。
    用法：
        @trace_timer(trace_type="tool_execution")
        def my_tool(x: int) -> int:
            return x * 2
    """
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            logger = TraceLogger()
            start = time.time()
            try:
                result = func(*args, **kwargs)
                duration_ms = (time.time() - start) * 1000
                logger._log(
                    logging.DEBUG,
                    f"[Timer] {func.__name__} completed in {duration_ms:.1f}ms",
                    trace_type=trace_type,
                    duration_ms=duration_ms,
                )
                return result
            except Exception as e:
                duration_ms = (time.time() - start) * 1000
                logger.error(
                    f"{func.__name__} failed: {e}",
                    duration_ms=duration_ms,
                    error_message=str(e),
                )
                raise
        return wrapper
    return decorator


def get_trace_logger() -> TraceLogger:
    """获取全局 TraceLogger 实例"""
    return TraceLogger()
