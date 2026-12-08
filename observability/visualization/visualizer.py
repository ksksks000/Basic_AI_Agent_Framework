"""
可观测性数据可视化：Visualizer 类。
支持：
  - 追踪数据可视化（生成 ASCII/文本图表）
  - 指标数据可视化
  - Agent 执行流程图
  - 输出为文本/JSON 格式
"""

import json
from datetime import datetime
from typing import Any, Optional


class Visualizer:
    """
    可观测性数据可视化器。
    将追踪数据和指标数据转换为可读的文本/ASCII 图表或 JSON 格式。
    """

    # ── 追踪数据可视化 ──

    def render_trace_timeline(self, spans: list[dict]) -> str:
        """
        渲染追踪时间线（ASCII 瀑布图）。
        spans 为 Span.to_dict() 的列表。
        """
        if not spans:
            return "(无追踪数据)"

        # 按 trace_id 分组
        traces: dict[str, list[dict]] = {}
        for span in spans:
            tid = span.get("trace_id", "unknown")
            traces.setdefault(tid, []).append(span)

        lines = []
        for trace_id, trace_spans in traces.items():
            lines.append(f"╔══ Trace: {trace_id[:12]}... ══╗")
            lines.append("")

            # 按 start_time 排序
            sorted_spans = sorted(trace_spans, key=lambda s: s.get("start_time", 0))

            # 找到全局起始时间
            min_start = min((s.get("start_time", 0) for s in sorted_spans), default=0)
            max_end = max((s.get("end_time", 0) for s in sorted_spans), default=0)
            total_duration = max_end - min_start if max_end > min_start else 1

            for span in sorted_spans:
                op = span.get("operation_name", "?")
                status = span.get("status", "ok")
                duration = span.get("duration_ms", 0)
                parent = span.get("parent_span_id")

                # 计算缩进（根据层级）
                depth = 0
                if parent:
                    parent_ids = {s.get("span_id") for s in sorted_spans}
                    # 简单估算深度
                    for s in sorted_spans:
                        if s.get("span_id") == parent:
                            depth = 1
                            break

                indent = "  " * depth

                # 状态图标
                icon = "✓" if status == "ok" else "✗"

                # 计算时间条
                start_offset = span.get("start_time", 0) - min_start
                bar_width = 40
                if total_duration > 0:
                    pos = int((start_offset / total_duration) * bar_width)
                    width = max(1, int((duration / (total_duration * 1000)) * bar_width)) if duration else 1
                else:
                    pos = 0
                    width = 1

                bar = " " * pos + "█" * min(width, bar_width - pos)

                lines.append(f"{indent}{icon} {op}")
                lines.append(f"{indent}  [{bar}] {duration:.1f}ms" if duration else f"{indent}  [...]")

                # 显示标签
                tags = span.get("tags", {})
                if tags:
                    tag_str = ", ".join(f"{k}={v}" for k, v in tags.items() if k not in ("service", "error"))
                    if tag_str:
                        lines.append(f"{indent}  tags: {tag_str}")

                lines.append("")

            lines.append(f"╚══ Total: {len(trace_spans)} spans ══╝")
            lines.append("")

        return "\n".join(lines)

    def render_trace_tree(self, spans: list[dict]) -> str:
        """
        渲染追踪树（父子层级结构）。
        """
        if not spans:
            return "(无追踪数据)"

        # 构建父子关系映射
        children_map: dict[Optional[str], list[dict]] = {}
        root_spans = []
        for span in spans:
            parent = span.get("parent_span_id")
            if parent is None:
                root_spans.append(span)
            else:
                children_map.setdefault(parent, []).append(span)

        lines = []

        def render_node(span: dict, prefix: str = "", is_last: bool = True):
            op = span.get("operation_name", "?")
            status = span.get("status", "ok")
            duration = span.get("duration_ms")
            icon = "✓" if status == "ok" else "✗"
            duration_str = f" ({duration:.1f}ms)" if duration else ""

            connector = "└── " if is_last else "├── "
            lines.append(f"{prefix}{connector}{icon} {op}{duration_str}")

            span_id = span.get("span_id")
            children = children_map.get(span_id, [])
            child_prefix = prefix + ("    " if is_last else "│   ")
            for i, child in enumerate(children):
                render_node(child, child_prefix, i == len(children) - 1)

        for i, root in enumerate(root_spans):
            render_node(root, "", i == len(root_spans) - 1)

        return "\n".join(lines)

    # ── 指标数据可视化 ──

    def render_counter(self, counter_data: dict) -> str:
        """渲染计数器指标"""
        name = counter_data.get("name", "?")
        value = counter_data.get("value", 0)
        desc = counter_data.get("description", "")

        lines = [f"Counter: {name}"]
        if desc:
            lines.append(f"  描述: {desc}")
        lines.append(f"  值: {value}")

        # 简单的条形图
        bar_len = min(value, 50)
        if value > 0:
            bar_len = max(1, int(50 * min(value / max(value, 1), 1.0)))
        lines.append(f"  [{'█' * bar_len}{'░' * (50 - bar_len)}] {value}")

        return "\n".join(lines)

    def render_histogram(self, histogram_data: dict) -> str:
        """渲染直方图指标"""
        name = histogram_data.get("name", "?")
        desc = histogram_data.get("description", "")
        count = histogram_data.get("count", 0)
        avg = histogram_data.get("avg")
        p50 = histogram_data.get("p50")
        p90 = histogram_data.get("p90")
        p99 = histogram_data.get("p99")
        min_val = histogram_data.get("min")
        max_val = histogram_data.get("max")
        buckets = histogram_data.get("buckets", {})

        lines = [f"Histogram: {name}"]
        if desc:
            lines.append(f"  描述: {desc}")
        lines.append(f"  样本数: {count}")
        if avg is not None:
            lines.append(f"  平均值: {avg:.2f}")
        if min_val is not None:
            lines.append(f"  最小值: {min_val:.2f}")
        if max_val is not None:
            lines.append(f"  最大值: {max_val:.2f}")
        if p50 is not None:
            lines.append(f"  P50: {p50:.2f}")
        if p90 is not None:
            lines.append(f"  P90: {p90:.2f}")
        if p99 is not None:
            lines.append(f"  P99: {p99:.2f}")

        # 分桶分布图
        if buckets and count > 0:
            lines.append("  分桶分布:")
            max_count = max(buckets.values()) if buckets else 1
            for bucket in sorted(
                [b for b in buckets if b != "+Inf"],
                key=lambda x: float(x)
            ):
                c = buckets[bucket]
                bar_len = int(30 * c / max_count) if max_count > 0 else 0
                lines.append(f"    ≤{bucket:>8} [{'█' * bar_len}{'░' * (30 - bar_len)}] {c}")
            inf_count = buckets.get("+Inf", 0)
            lines.append(f"    +Inf     [{'█' * 30}] {inf_count}")

        return "\n".join(lines)

    def render_gauge(self, gauge_data: dict) -> str:
        """渲染仪表盘指标"""
        name = gauge_data.get("name", "?")
        value = gauge_data.get("value", 0)
        desc = gauge_data.get("description", "")

        lines = [f"Gauge: {name}"]
        if desc:
            lines.append(f"  描述: {desc}")
        lines.append(f"  当前值: {value}")

        return "\n".join(lines)

    def render_metrics_summary(self, metrics_data: dict) -> str:
        """
        渲染指标汇总报告。
        metrics_data 为 MetricsCollector.collect_all() 的返回值。
        """
        lines = []
        lines.append(f"╔══ 指标汇总: {metrics_data.get('service', '?')} ══╗")
        lines.append(f"  采集时间: {metrics_data.get('timestamp', '?')}")
        lines.append("")

        counters = metrics_data.get("counters", {})
        histograms = metrics_data.get("histograms", {})
        gauges = metrics_data.get("gauges", {})

        if counters:
            lines.append("── 计数器 ──")
            for name, data in counters.items():
                lines.append(f"  {name}: {data.get('value', 0)}")
            lines.append("")

        if histograms:
            lines.append("── 直方图 ──")
            for name, data in histograms.items():
                count = data.get("count", 0)
                avg = data.get("avg")
                avg_str = f", avg={avg:.2f}" if avg else ""
                lines.append(f"  {name}: {count} samples{avg_str}")
            lines.append("")

        if gauges:
            lines.append("── 仪表盘 ──")
            for name, data in gauges.items():
                lines.append(f"  {name}: {data.get('value', 0)}")
            lines.append("")

        total = len(counters) + len(histograms) + len(gauges)
        lines.append(f"╚══ 共 {total} 个指标 ══╝")

        return "\n".join(lines)

    # ── Agent 执行流程图 ──

    def render_agent_flow(self, tasks: list[dict]) -> str:
        """
        渲染 Agent 执行流程图。
        tasks 为 AgentManager 返回的 tasks 列表。
        每个 task 包含: task_id, agent, description, status, result_preview
        """
        if not tasks:
            return "(无任务执行记录)"

        lines = []
        lines.append("╔══ Agent 执行流程 ══╗")
        lines.append("")

        for i, task in enumerate(tasks):
            agent = task.get("agent", "?")
            desc = task.get("description", "?")[:50]
            status = task.get("status", "?")
            task_id = task.get("task_id", "?")[:8]

            icon = "✓" if status == "completed" else "✗"
            agent_icon = {"Manager": "M", "Researcher": "R", "Writer": "W"}.get(agent, "?")

            lines.append(f"  [{icon}] [{agent_icon}] {agent}")
            lines.append(f"      任务: {desc}...")
            lines.append(f"      ID: {task_id}")

            if i < len(tasks) - 1:
                lines.append("      │")
                lines.append("      ▼")

        lines.append("")
        completed = sum(1 for t in tasks if t.get("status") == "completed")
        lines.append(f"╚══ 结果: {completed}/{len(tasks)} 完成 ══╝")

        return "\n".join(lines)

    # ── JSON 输出 ──

    def to_json(self, data: Any, pretty: bool = True) -> str:
        """将任意数据转换为 JSON 字符串"""
        if pretty:
            return json.dumps(data, ensure_ascii=False, indent=2, default=str)
        return json.dumps(data, ensure_ascii=False, default=str)

    def render_full_report(self, spans: list[dict], metrics_data: dict, tasks: list[dict] = None) -> str:
        """
        渲染完整的可观测性报告，包含追踪、指标和 Agent 流程。
        """
        lines = []
        lines.append("=" * 60)
        lines.append("  可观测性报告")
        lines.append(f"  生成时间: {datetime.now().isoformat()}")
        lines.append("=" * 60)
        lines.append("")

        # 追踪部分
        if spans:
            lines.append("── 追踪时间线 ──")
            lines.append(self.render_trace_timeline(spans))
            lines.append("")

        # Agent 流程
        if tasks:
            lines.append("── Agent 执行流程 ──")
            lines.append(self.render_agent_flow(tasks))
            lines.append("")

        # 指标部分
        if metrics_data:
            lines.append("── 指标汇总 ──")
            lines.append(self.render_metrics_summary(metrics_data))

        return "\n".join(lines)

    def __repr__(self):
        return "Visualizer()"
