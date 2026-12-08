"""
分布式链路追踪实现：Tracer 和 Span 类。
支持：
  - 分布式链路追踪（跨服务/Agent 追踪）
  - Span 创建与管理（开始/结束/标注）
  - 追踪上下文传播（trace_id / span_id 传递）
  - 追踪数据导出（JSONL 格式）
"""

import json
import time
import uuid
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Optional


# 追踪数据输出目录
TRACE_EXPORT_DIR = Path(__file__).resolve().parent.parent.parent / "logs" / "traces"


class Span:
    """
    链路追踪中的单个 Span，表示一次操作的开始与结束。
    每个 Span 记录操作名称、开始/结束时间、标签、日志等信息。
    """

    def __init__(
        self,
        trace_id: str,
        span_id: str,
        operation_name: str,
        parent_span_id: Optional[str] = None,
        tracer: Optional["Tracer"] = None,
    ):
        self.trace_id = trace_id
        self.span_id = span_id
        self.operation_name = operation_name
        self.parent_span_id = parent_span_id
        self.tracer = tracer

        self.start_time: Optional[float] = None
        self.end_time: Optional[float] = None
        self.status: str = "ok"  # ok / error
        self.tags: dict[str, Any] = {}
        self.logs: list[dict] = []

    def start(self) -> "Span":
        """开始 Span，记录起始时间"""
        self.start_time = time.time()
        return self

    def finish(self, status: str = "ok") -> "Span":
        """结束 Span，记录结束时间和状态"""
        self.end_time = time.time()
        self.status = status
        if self.tracer:
            self.tracer._on_span_finish(self)
        return self

    def set_tag(self, key: str, value: Any) -> "Span":
        """设置标签（键值对），用于标注 Span 的属性"""
        self.tags[key] = value
        return self

    def log(self, message: str, **fields) -> "Span":
        """记录 Span 内的事件日志"""
        entry = {
            "timestamp": time.time(),
            "message": message,
        }
        entry.update(fields)
        self.logs.append(entry)
        return self

    def set_error(self, error_message: str, error_type: str = "Exception") -> "Span":
        """标记 Span 为错误状态"""
        self.status = "error"
        self.set_tag("error", True)
        self.set_tag("error.message", error_message)
        self.set_tag("error.type", error_type)
        return self

    @property
    def duration_ms(self) -> Optional[float]:
        """计算 Span 持续时间（毫秒）"""
        if self.start_time is not None and self.end_time is not None:
            return (self.end_time - self.start_time) * 1000
        return None

    def to_dict(self) -> dict:
        """将 Span 序列化为字典"""
        return {
            "trace_id": self.trace_id,
            "span_id": self.span_id,
            "parent_span_id": self.parent_span_id,
            "operation_name": self.operation_name,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "duration_ms": self.duration_ms,
            "status": self.status,
            "tags": self.tags,
            "logs": self.logs,
        }

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if exc_type is not None:
            self.set_error(str(exc_val), error_type=exc_type.__name__ if exc_type else "Exception")
        self.finish()
        return False

    def __repr__(self):
        return (
            f"Span(trace_id={self.trace_id[:8]}..., span_id={self.span_id[:8]}..., "
            f"op={self.operation_name}, status={self.status})"
        )


class Tracer:
    """
    分布式链路追踪器。
    管理追踪的生命周期：创建 Trace、创建 Span、上下文传播、数据导出。
    线程安全：每个线程维护自己的活跃 Span 栈。
    """

    def __init__(self, service_name: str = "ai-agent-framework", export_dir: str = None):
        self.service_name = service_name
        self.export_dir = Path(export_dir) if export_dir else TRACE_EXPORT_DIR
        self.export_dir.mkdir(parents=True, exist_ok=True)

        # 线程本地存储：每个线程维护自己的活跃 Span 栈
        self._local = threading.local()
        # 所有已完成的 Span，用于导出
        self._finished_spans: list[Span] = []
        self._lock = threading.Lock()

    def _get_span_stack(self) -> list[Span]:
        """获取当前线程的 Span 栈"""
        if not hasattr(self._local, "span_stack"):
            self._local.span_stack = []
        return self._local.span_stack

    @property
    def current_span(self) -> Optional[Span]:
        """获取当前线程的活跃 Span"""
        stack = self._get_span_stack()
        return stack[-1] if stack else None

    @property
    def current_trace_id(self) -> Optional[str]:
        """获取当前线程的 trace_id"""
        span = self.current_span
        return span.trace_id if span else None

    def start_trace(self, operation_name: str, tags: dict = None) -> Span:
        """
        开启一个新的追踪（新的 trace_id）。
        通常在请求入口处调用。
        """
        trace_id = uuid.uuid4().hex
        span_id = uuid.uuid4().hex
        span = Span(
            trace_id=trace_id,
            span_id=span_id,
            operation_name=operation_name,
            tracer=self,
        )
        if tags:
            for k, v in tags.items():
                span.set_tag(k, v)
        span.set_tag("service", self.service_name)
        span.start()

        # 压入当前线程的 Span 栈
        self._get_span_stack().append(span)
        return span

    def start_span(self, operation_name: str, tags: dict = None) -> Span:
        """
        在当前追踪中创建子 Span。
        自动继承当前线程的 trace_id，并设置 parent_span_id。
        """
        parent = self.current_span
        if parent is None:
            return self.start_trace(operation_name, tags)

        span_id = uuid.uuid4().hex
        span = Span(
            trace_id=parent.trace_id,
            span_id=span_id,
            operation_name=operation_name,
            parent_span_id=parent.span_id,
            tracer=self,
        )
        if tags:
            for k, v in tags.items():
                span.set_tag(k, v)
        span.set_tag("service", self.service_name)
        span.start()

        self._get_span_stack().append(span)
        return span

    def finish_span(self, span: Span, status: str = "ok"):
        """结束指定的 Span，并从当前线程栈中弹出"""
        span.finish(status=status)
        stack = self._get_span_stack()
        if stack and stack[-1] is span:
            stack.pop()

    def _on_span_finish(self, span: Span):
        """Span 完成时的回调，将 Span 加入已完成列表"""
        with self._lock:
            self._finished_spans.append(span)

    def get_context(self) -> dict:
        """
        获取当前追踪上下文，用于跨服务/Agent 传播。
        返回包含 trace_id 和当前 span_id 的字典。
        """
        span = self.current_span
        if span is None:
            return {}
        return {
            "trace_id": span.trace_id,
            "span_id": span.span_id,
            "service": self.service_name,
        }

    def inject_context(self, carrier: dict) -> dict:
        """
        将追踪上下文注入到载体（如 HTTP Header、消息头）中。
        用于跨服务传播追踪信息。
        """
        ctx = self.get_context()
        if ctx:
            carrier["x-trace-id"] = ctx["trace_id"]
            carrier["x-span-id"] = ctx["span_id"]
            carrier["x-trace-service"] = ctx["service"]
        return carrier

    def extract_context(self, carrier: dict) -> Optional[str]:
        """
        从载体中提取追踪上下文，返回 trace_id。
        用于接收跨服务传播的追踪信息。
        """
        return carrier.get("x-trace-id")

    def get_trace_spans(self, trace_id: str) -> list[Span]:
        """获取指定 trace_id 的所有已完成 Span"""
        with self._lock:
            return [s for s in self._finished_spans if s.trace_id == trace_id]

    def export_spans(self, trace_id: str = None) -> str:
        """
        导出追踪数据为 JSONL 格式。
        如果指定 trace_id，只导出该追踪的 Span；否则导出所有。
        返回导出文件路径。
        """
        with self._lock:
            if trace_id:
                spans = [s for s in self._finished_spans if s.trace_id == trace_id]
            else:
                spans = list(self._finished_spans)

        if not spans:
            return ""

        now = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"trace_{trace_id[:8] if trace_id else 'all'}_{now}.jsonl" if trace_id else f"traces_all_{now}.jsonl"
        filepath = self.export_dir / filename

        with open(filepath, "w", encoding="utf-8") as f:
            for span in spans:
                data = span.to_dict()
                # 将时间戳转为可读格式
                if data.get("start_time"):
                    data["start_time_iso"] = datetime.fromtimestamp(data["start_time"]).isoformat()
                if data.get("end_time"):
                    data["end_time_iso"] = datetime.fromtimestamp(data["end_time"]).isoformat()
                f.write(json.dumps(data, ensure_ascii=False, default=str) + "\n")

        return str(filepath)

    def clear(self):
        """清除所有已完成的 Span 记录"""
        with self._lock:
            self._finished_spans.clear()

    @property
    def span_count(self) -> int:
        """已完成的 Span 总数"""
        with self._lock:
            return len(self._finished_spans)

    def __repr__(self):
        return f"Tracer(service={self.service_name}, spans={self.span_count})"
