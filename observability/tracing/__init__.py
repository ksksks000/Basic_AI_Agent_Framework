"""
分布式链路追踪模块：提供 Tracer 和 Span 类，支持分布式追踪、上下文传播与数据导出。
"""

from observability.tracing.tracer import Tracer, Span

__all__ = ["Tracer", "Span"]
