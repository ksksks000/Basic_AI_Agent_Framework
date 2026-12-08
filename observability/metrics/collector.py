"""
指标采集器：MetricsCollector 类。
支持：
  - 计数器（Counter）：单调递增的计数指标
  - 直方图（Histogram）：分布统计（平均值、分位数等）
  - 仪表盘（Gauge）：可增可减的当前值指标
  - 指标采集与聚合
  - 指标导出（JSON 格式）
"""

import json
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Optional


# 指标导出目录
METRICS_EXPORT_DIR = Path(__file__).resolve().parent.parent.parent / "logs" / "metrics"


class Counter:
    """
    计数器指标：只能递增，用于统计请求次数、错误次数等。
    """

    def __init__(self, name: str, description: str = "", labels: dict = None):
        self.name = name
        self.description = description
        self.labels = labels or {}
        self._value = 0
        self._lock = threading.Lock()

    def increment(self, amount: int = 1):
        """递增计数器（amount 必须为正数）"""
        if amount < 0:
            raise ValueError("Counter 只能递增，amount 必须 >= 0")
        with self._lock:
            self._value += amount

    @property
    def value(self) -> int:
        """获取当前计数值"""
        with self._lock:
            return self._value

    def to_dict(self) -> dict:
        return {
            "type": "counter",
            "name": self.name,
            "description": self.description,
            "labels": self.labels,
            "value": self.value,
        }


class Histogram:
    """
    直方图指标：记录值的分布情况，用于统计延迟、响应大小等。
    自动计算：计数、总和、平均值、最小值、最大值。
    """

    def __init__(self, name: str, description: str = "", buckets: list[float] = None, labels: dict = None):
        self.name = name
        self.description = description
        self.labels = labels or {}

        # 默认分桶边界（毫秒级延迟常用）
        self.buckets = sorted(buckets or [10, 50, 100, 250, 500, 1000, 2500, 5000, 10000])
        self._bucket_counts: dict[float, int] = {b: 0 for b in self.buckets}
        self._bucket_counts["+Inf"] = 0

        self._values: list[float] = []
        self._sum = 0.0
        self._count = 0
        self._min: Optional[float] = None
        self._max: Optional[float] = None
        self._lock = threading.Lock()

    def observe(self, value: float):
        """记录一个观测值"""
        with self._lock:
            self._values.append(value)
            self._sum += value
            self._count += 1

            if self._min is None or value < self._min:
                self._min = value
            if self._max is None or value > self._max:
                self._max = value

            # 更新分桶计数
            for b in self.buckets:
                if value <= b:
                    self._bucket_counts[b] += 1
            self._bucket_counts["+Inf"] += 1

    @property
    def count(self) -> int:
        with self._lock:
            return self._count

    @property
    def sum(self) -> float:
        with self._lock:
            return self._sum

    @property
    def avg(self) -> Optional[float]:
        with self._lock:
            return self._sum / self._count if self._count > 0 else None

    @property
    def min_value(self) -> Optional[float]:
        with self._lock:
            return self._min

    @property
    def max_value(self) -> Optional[float]:
        with self._lock:
            return self._max

    def percentile(self, p: float) -> Optional[float]:
        """计算第 p 百分位数（0-100）"""
        with self._lock:
            if not self._values:
                return None
            sorted_vals = sorted(self._values)
            idx = int(len(sorted_vals) * p / 100)
            idx = min(idx, len(sorted_vals) - 1)
            return sorted_vals[idx]

    def to_dict(self) -> dict:
        return {
            "type": "histogram",
            "name": self.name,
            "description": self.description,
            "labels": self.labels,
            "count": self.count,
            "sum": self.sum,
            "avg": self.avg,
            "min": self.min_value,
            "max": self.max_value,
            "p50": self.percentile(50),
            "p90": self.percentile(90),
            "p99": self.percentile(99),
            "buckets": dict(self._bucket_counts),
        }


class Gauge:
    """
    仪表盘指标：可增可减，用于记录当前值（如内存使用、活跃连接数）。
    """

    def __init__(self, name: str, description: str = "", labels: dict = None):
        self.name = name
        self.description = description
        self.labels = labels or {}
        self._value = 0.0
        self._lock = threading.Lock()

    def set(self, value: float):
        """设置当前值"""
        with self._lock:
            self._value = value

    def increment(self, amount: float = 1):
        """增加值"""
        with self._lock:
            self._value += amount

    def decrement(self, amount: float = 1):
        """减少值"""
        with self._lock:
            self._value -= amount

    @property
    def value(self) -> float:
        with self._lock:
            return self._value

    def to_dict(self) -> dict:
        return {
            "type": "gauge",
            "name": self.name,
            "description": self.description,
            "labels": self.labels,
            "value": self.value,
        }


class MetricsCollector:
    """
    指标采集器：统一管理 Counter、Histogram、Gauge 指标。
    支持指标注册、采集、聚合和导出。
    """

    def __init__(self, service_name: str = "ai-agent-framework", export_dir: str = None):
        self.service_name = service_name
        self.export_dir = Path(export_dir) if export_dir else METRICS_EXPORT_DIR
        self.export_dir.mkdir(parents=True, exist_ok=True)

        self._counters: dict[str, Counter] = {}
        self._histograms: dict[str, Histogram] = {}
        self._gauges: dict[str, Gauge] = {}
        self._lock = threading.Lock()

    # ── 注册指标 ──

    def register_counter(self, name: str, description: str = "", labels: dict = None) -> Counter:
        """注册计数器指标"""
        with self._lock:
            if name in self._counters:
                return self._counters[name]
            counter = Counter(name, description, labels)
            self._counters[name] = counter
            return counter

    def register_histogram(self, name: str, description: str = "", buckets: list[float] = None, labels: dict = None) -> Histogram:
        """注册直方图指标"""
        with self._lock:
            if name in self._histograms:
                return self._histograms[name]
            histogram = Histogram(name, description, buckets, labels)
            self._histograms[name] = histogram
            return histogram

    def register_gauge(self, name: str, description: str = "", labels: dict = None) -> Gauge:
        """注册仪表盘指标"""
        with self._lock:
            if name in self._gauges:
                return self._gauges[name]
            gauge = Gauge(name, description, labels)
            self._gauges[name] = gauge
            return gauge

    # ── 获取指标 ──

    def get_counter(self, name: str) -> Optional[Counter]:
        return self._counters.get(name)

    def get_histogram(self, name: str) -> Optional[Histogram]:
        return self._histograms.get(name)

    def get_gauge(self, name: str) -> Optional[Gauge]:
        return self._gauges.get(name)

    # ── 便捷方法 ──

    def increment_counter(self, name: str, amount: int = 1):
        """递增计数器（自动注册如果不存在）"""
        counter = self.get_counter(name)
        if counter is None:
            counter = self.register_counter(name)
        counter.increment(amount)

    def observe_histogram(self, name: str, value: float):
        """记录直方图观测值（自动注册如果不存在）"""
        histogram = self.get_histogram(name)
        if histogram is None:
            histogram = self.register_histogram(name)
        histogram.observe(value)

    def set_gauge(self, name: str, value: float):
        """设置仪表盘值（自动注册如果不存在）"""
        gauge = self.get_gauge(name)
        if gauge is None:
            gauge = self.register_gauge(name)
        gauge.set(value)

    # ── 聚合与导出 ──

    def collect_all(self) -> dict:
        """采集所有指标的当前值"""
        with self._lock:
            return {
                "service": self.service_name,
                "timestamp": datetime.now().isoformat(),
                "counters": {k: v.to_dict() for k, v in self._counters.items()},
                "histograms": {k: v.to_dict() for k, v in self._histograms.items()},
                "gauges": {k: v.to_dict() for k, v in self._gauges.items()},
            }

    def export_json(self, filepath: str = None) -> str:
        """
        导出所有指标为 JSON 格式。
        返回导出文件路径。
        """
        data = self.collect_all()

        if filepath is None:
            now = datetime.now().strftime("%Y%m%d_%H%M%S")
            filepath = str(self.export_dir / f"metrics_{now}.json")

        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2, default=str)

        return filepath

    @property
    def metric_names(self) -> list[str]:
        """获取所有已注册指标名称"""
        names = list(self._counters.keys())
        names.extend(self._histograms.keys())
        names.extend(self._gauges.keys())
        return names

    @property
    def metric_count(self) -> int:
        """获取已注册指标总数"""
        return len(self._counters) + len(self._histograms) + len(self._gauges)

    def __repr__(self):
        return (
            f"MetricsCollector(service={self.service_name}, "
            f"counters={len(self._counters)}, "
            f"histograms={len(self._histograms)}, "
            f"gauges={len(self._gauges)})"
        )
