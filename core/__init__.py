"""
Core 模块：提供框架核心功能，包括配置、LLM 客户端、对话管理、
推理引擎、Agent 基类，以及运行时、调度、事件总线和生命周期管理。
"""

# 原有模块
from core.config import Config
from core.llm_client import LLMClient
from core.conversation import Conversation
from core.react import ReActEngine
from core.agent import Agent

# 新增子模块
from core.llm import LLMClient as LLMClient
from core.context import Conversation as Conversation
from core.event_bus import EventBus, Event
from core.scheduler import Scheduler, TaskPriority
from core.lifecycle import LifecycleManager, LifecycleState
from core.runtime import Runtime

__all__ = [
    # 原有
    "Config",
    "LLMClient",
    "Conversation",
    "ReActEngine",
    "Agent",
    # 新增
    "EventBus",
    "Event",
    "Scheduler",
    "TaskPriority",
    "LifecycleManager",
    "LifecycleState",
    "Runtime",
]
