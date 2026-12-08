"""
Planner 模块：负责任务规划，与 AgentManager 的 _plan 方法集成。
核心职责：
  - 分析用户请求，判断是否需要拆解
  - 生成执行计划（步骤、分配 Agent）
  - 计划优化（合并相似步骤、减少冗余）
"""

import json
from typing import Optional
from core.config import Config
from core.llm_client import LLMClient

# 最大子任务数限制
MAX_PLAN_STEPS = 5

PLANNER_SYSTEM_PROMPT = """你是一个专业的任务规划师。你的职责是：
1. 分析用户的请求，判断是否需要拆解为子任务
2. 如果需要拆解，制定执行计划，指定每个子任务由哪个 Agent 负责
3. 可用的 Agent 有：
   - Researcher：负责搜索信息、调研、数据收集
   - Writer：负责内容创作、文章撰写、信息整理
4. 输出格式为 JSON：
   {
     "needs_decomposition": true/false,
     "plan": [
       {"step": 1, "agent": "Researcher", "task": "搜索AI的发展历史"},
       {"step": 2, "agent": "Writer", "task": "基于搜索结果写一篇关于AI的短文"}
     ]
   }
5. 如果不需要拆解（简单问题），直接回答：
   {"needs_decomposition": false, "direct_answer": "你的回答"}

重要规则：
- 简单问题（闲聊、简单事实）不需要拆解，直接回答
- 复杂任务（需要调研+创作、多步骤）才需要拆解
- 每次最多拆解为 {max_steps} 个子任务
- Researcher 负责信息收集，Writer 负责内容创作
- Writer 的任务描述中应包含 Researcher 的结果摘要
- 避免冗余步骤，相似任务应合并
"""


class PlanStep:
    """执行计划中的单个步骤"""

    def __init__(self, step: int, agent: str, task: str):
        self.step = step
        self.agent = agent
        self.task = task

    def to_dict(self) -> dict:
        return {"step": self.step, "agent": self.agent, "task": self.task}

    @classmethod
    def from_dict(cls, data: dict) -> "PlanStep":
        return cls(
            step=data.get("step", 0),
            agent=data.get("agent", "Researcher"),
            task=data.get("task", ""),
        )

    def __repr__(self) -> str:
        return f"PlanStep(step={self.step}, agent={self.agent}, task={self.task[:30]}...)"


class Plan:
    """执行计划，包含多个步骤"""

    def __init__(self, steps: list[PlanStep] = None):
        self.steps = steps or []

    def add_step(self, agent: str, task: str) -> PlanStep:
        """添加一个步骤"""
        step_num = len(self.steps) + 1
        plan_step = PlanStep(step=step_num, agent=agent, task=task)
        self.steps.append(plan_step)
        return plan_step

    def to_list(self) -> list[dict]:
        """转为字典列表"""
        return [s.to_dict() for s in self.steps]

    @classmethod
    def from_list(cls, data: list[dict]) -> "Plan":
        """从字典列表创建计划"""
        steps = [PlanStep.from_dict(d) for d in data]
        return cls(steps=steps)

    def __len__(self) -> int:
        return len(self.steps)

    def __repr__(self) -> str:
        return f"Plan(steps={len(self.steps)})"


class Planner:
    """
    任务规划器，负责分析用户请求并生成执行计划。

    核心功能：
    - 分析用户请求，判断是否需要拆解
    - 生成执行计划（步骤、分配 Agent）
    - 计划优化（合并相似步骤、减少冗余）
    """

    def __init__(self, llm_client: LLMClient = None, max_steps: int = MAX_PLAN_STEPS):
        self.config = Config()
        self.llm_client = llm_client or LLMClient(self.config)
        self.max_steps = max_steps

    def analyze_and_plan(self, user_input: str) -> dict:
        """
        分析用户请求，判断是否需要拆解，并生成执行计划。

        Args:
            user_input: 用户输入

        Returns:
            {
                "needs_decomposition": bool,
                "plan": list[dict],       # 执行计划步骤列表
                "direct_answer": str,      # 不需要拆解时的直接回答
            }
        """
        # 使用 LLM 分析并生成计划
        plan_result = self._generate_plan(user_input)

        if not plan_result.get("needs_decomposition", False):
            return plan_result

        # 对计划进行优化
        raw_plan = plan_result.get("plan", [])
        optimized_plan = self._optimize_plan(raw_plan)

        plan_result["plan"] = optimized_plan
        return plan_result

    def _generate_plan(self, user_input: str) -> dict:
        """
        使用 LLM 生成执行计划。
        """
        system_prompt = PLANNER_SYSTEM_PROMPT.format(max_steps=self.max_steps)
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"请分析以下请求并制定执行计划：\n{user_input}"},
        ]

        try:
            response = self.llm_client.chat(messages, temperature=0.3)
            return self._parse_plan_response(response)
        except Exception:
            return {"needs_decomposition": False, "direct_answer": ""}

    def _parse_plan_response(self, response: str) -> dict:
        """解析 LLM 返回的 JSON 计划"""
        try:
            json_start = response.find("{")
            json_end = response.rfind("}") + 1
            if json_start >= 0 and json_end > json_start:
                json_str = response[json_start:json_end]
                return json.loads(json_str)
        except json.JSONDecodeError:
            pass

        return {"needs_decomposition": False, "direct_answer": response}

    def _optimize_plan(self, raw_plan: list[dict]) -> list[dict]:
        """
        优化执行计划：合并相似步骤、减少冗余、限制步骤数。

        优化策略：
        1. 合并连续分配给同一 Agent 的步骤
        2. 去除空任务描述的步骤
        3. 限制最大步骤数
        4. 重新编号步骤
        """
        if not raw_plan:
            return raw_plan

        # 过滤空任务
        filtered = [s for s in raw_plan if s.get("task", "").strip()]

        # 合并连续分配给同一 Agent 的步骤
        merged = []
        for step in filtered:
            if (
                merged
                and merged[-1].get("agent") == step.get("agent")
            ):
                # 合并任务描述
                existing_task = merged[-1].get("task", "")
                new_task = step.get("task", "")
                merged[-1]["task"] = f"{existing_task}；同时{new_task}"
            else:
                merged.append(dict(step))

        # 限制最大步骤数
        if len(merged) > self.max_steps:
            merged = merged[: self.max_steps]

        # 重新编号
        for i, step in enumerate(merged, 1):
            step["step"] = i

        return merged

    def create_plan_from_dict(self, plan_data: list[dict]) -> Plan:
        """
        从字典列表创建 Plan 对象。

        Args:
            plan_data: 步骤字典列表

        Returns:
            Plan 对象
        """
        return Plan.from_list(plan_data)

    def __repr__(self) -> str:
        return f"Planner(max_steps={self.max_steps})"
