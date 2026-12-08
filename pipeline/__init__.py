"""
流水线编排模块：支持顺序/并行/条件分支的流水线编排，
提供 PipelineStep 定义和 Pipeline 执行器。
"""

from pipeline.pipeline import Pipeline, PipelineStep, PipelineResult, StepStatus, StepType

__all__ = ["Pipeline", "PipelineStep", "PipelineResult", "StepStatus", "StepType"]
