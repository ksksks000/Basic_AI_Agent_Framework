"""
结构化日志增强器：LogEnhancer 类。
支持：
  - 增强日志（结构化字段、上下文关联）
  - 日志级别动态调整
  - 日志过滤与路由
  - 与现有 utils/logger.py 的 TraceLogger 集成
"""

import logging
import json
import re
from datetime import datetime
from typing import Any, Callable, Optional


class LogEnhancer:
    """
    日志增强器，为现有日志系统添加结构化字段、上下文关联、动态级别调整等能力。
    与 utils/logger.py 的 TraceLogger 无缝集成。
    """

    def __init__(self, logger_name: str = "ai_agent_framework"):
        self.logger_name = logger_name
        self._logger = logging.getLogger(logger_name)

        # 上下文字段：每条日志都会自动附加这些字段
        self._context: dict[str, Any] = {}

        # 日志过滤器列表
        self._filters: list[Callable[[dict], bool]] = []

        # 日志路由：按条件将日志发送到不同处理器
        self._routes: list[dict] = []

        # 动态日志级别覆盖（按 logger 名称）
        self._level_overrides: dict[str, int] = {}

    # ── 上下文管理 ──

    def set_context(self, **fields):
        """设置全局上下文字段，后续所有日志都会携带这些字段"""
        self._context.update(fields)

    def clear_context(self):
        """清除所有全局上下文字段"""
        self._context.clear()

    def remove_context(self, key: str):
        """移除指定的上下文字段"""
        self._context.pop(key, None)

    def get_context(self) -> dict:
        """获取当前全局上下文"""
        return dict(self._context)

    # ── 结构化日志 ──

    def enhanced_log(self, level: int, message: str, **extra_fields):
        """
        发送增强日志，自动附加上下文字段和结构化信息。
        """
        # 合并上下文和额外字段
        log_data = dict(self._context)
        log_data.update(extra_fields)
        log_data["message"] = message
        log_data["level"] = logging.getLevelName(level)
        log_data["timestamp"] = datetime.now().isoformat()
        log_data["logger"] = self.logger_name

        # 应用过滤器
        if not self._apply_filters(log_data):
            return

        # 应用路由
        routed = self._apply_routes(log_data)
        if routed:
            return

        # 通过标准 logging 输出
        extra = {k: v for k, v in log_data.items() if k not in ("message", "level", "timestamp", "logger")}
        self._logger.log(level, message, extra=extra)

    def info(self, message: str, **fields):
        """增强的 INFO 级别日志"""
        self.enhanced_log(logging.INFO, message, **fields)

    def debug(self, message: str, **fields):
        """增强的 DEBUG 级别日志"""
        self.enhanced_log(logging.DEBUG, message, **fields)

    def warning(self, message: str, **fields):
        """增强的 WARNING 级别日志"""
        self.enhanced_log(logging.WARNING, message, **fields)

    def error(self, message: str, **fields):
        """增强的 ERROR 级别日志"""
        self.enhanced_log(logging.ERROR, message, **fields)

    # ── 日志级别动态调整 ──

    def set_level(self, level: int, logger_name: str = None):
        """
        动态调整日志级别。
        如果指定 logger_name，只调整该 logger；否则调整本增强器关联的 logger。
        """
        name = logger_name or self.logger_name
        self._level_overrides[name] = level
        logging.getLogger(name).setLevel(level)

    def reset_level(self, logger_name: str = None):
        """重置日志级别为默认（INFO）"""
        name = logger_name or self.logger_name
        self._level_overrides.pop(name, None)
        logging.getLogger(name).setLevel(logging.INFO)

    def get_effective_level(self, logger_name: str = None) -> int:
        """获取当前生效的日志级别"""
        name = logger_name or self.logger_name
        return logging.getLogger(name).getEffectiveLevel()

    # ── 日志过滤 ──

    def add_filter(self, filter_fn: Callable[[dict], bool]):
        """
        添加日志过滤器。
        filter_fn 接收日志数据字典，返回 True 表示允许输出，False 表示过滤掉。
        """
        self._filters.append(filter_fn)

    def remove_filter(self, filter_fn: Callable[[dict], bool]):
        """移除日志过滤器"""
        if filter_fn in self._filters:
            self._filters.remove(filter_fn)

    def _apply_filters(self, log_data: dict) -> bool:
        """应用所有过滤器，任一过滤器返回 False 则过滤掉"""
        for f in self._filters:
            if not f(log_data):
                return False
        return True

    # ── 日志路由 ──

    def add_route(self, condition: Callable[[dict], bool], handler: Callable[[dict], None]):
        """
        添加日志路由规则。
        当 condition(log_data) 为 True 时，将日志交给 handler 处理，不再走默认输出。
        """
        self._routes.append({"condition": condition, "handler": handler})

    def _apply_routes(self, log_data: dict) -> bool:
        """应用路由规则，如果匹配到路由则返回 True（已处理）"""
        for route in self._routes:
            if route["condition"](log_data):
                route["handler"](log_data)
                return True
        return False

    # ── 与 TraceLogger 集成 ──

    def bind_trace_logger(self, trace_logger=None):
        """
        与 utils/logger.py 的 TraceLogger 绑定。
        增强日志会同时通过 TraceLogger 的语义化方法输出。
        """
        if trace_logger is None:
            try:
                from utils.logger import get_trace_logger
                trace_logger = get_trace_logger()
            except ImportError:
                return

        self._trace_logger = trace_logger

        # 添加路由：将增强日志同步到 TraceLogger
        def route_to_trace_logger(log_data: dict):
            msg = log_data.get("message", "")
            level = log_data.get("level", "INFO")
            extra = {k: v for k, v in log_data.items() if k not in ("message", "level", "timestamp", "logger")}

            if level == "ERROR" and self._trace_logger:
                self._trace_logger.error(msg, **extra)
            elif self._trace_logger:
                self._trace_logger.system_event(msg, **extra)

        self.add_route(
            condition=lambda data: hasattr(self, "_trace_logger"),
            handler=route_to_trace_logger,
        )

    # ── 便捷方法 ──

    def with_fields(self, **fields) -> "LogEnhancer":
        """创建一个携带临时字段的增强器（链式调用）"""
        child = LogEnhancer(self.logger_name)
        child._context = dict(self._context)
        child._context.update(fields)
        child._filters = list(self._filters)
        child._routes = list(self._routes)
        if hasattr(self, "_trace_logger"):
            child._trace_logger = self._trace_logger
        return child

    def format_structured(self, log_data: dict) -> str:
        """将日志数据格式化为结构化 JSON 字符串"""
        return json.dumps(log_data, ensure_ascii=False, default=str)

    def __repr__(self):
        return (
            f"LogEnhancer(logger={self.logger_name}, "
            f"context_fields={list(self._context.keys())}, "
            f"filters={len(self._filters)}, routes={len(self._routes)})"
        )
