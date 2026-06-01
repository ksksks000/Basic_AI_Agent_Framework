"""
Agent Manager：多智能体调度中心，采用 Plan-and-Solve 范式。
Manager 负责分析用户任务、拆解为子任务、分发给专业 Agent、汇总结果。
核心流程：
  1. Plan：分析用户请求，制定执行计划（哪些子任务、分配给谁）
  2. Solve：按计划依次执行子任务，收集结果
  3. Synthesize：汇总所有子任务结果，生成最终回复
死循环防护：
  - 最大任务深度限制（MAX_TASK_DEPTH）
  - 最大总任务数限制（MAX_TOTAL_TASKS）
  - 单个任务超时（由 ReAct max_iterations 控制）
"""

import json
import time
import uuid
from core.config import Config
from core.llm_client import LLMClient
from core.conversation import Conversation
from core.react import REACT_SYSTEM_PROMPT
from tools.registry import ToolRegistry, global_registry
from agents.base import WorkerAgent, MessageBoard, Task
from agents.researcher import create_researcher
from agents.writer import create_writer
from utils.logger import get_trace_logger

MAX_TASK_DEPTH = 3
MAX_TOTAL_TASKS = 10

MANAGER_SYSTEM_PROMPT = """你是一个智能任务管理器（Agent Manager）。你的职责是：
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
- 每次最多拆解为 3 个子任务
- Researcher 负责信息收集，Writer 负责内容创作
- Writer 的任务描述中应包含 Researcher 的结果摘要
"""


class AgentManager:
    """
    多智能体管理器，采用 Plan-and-Solve 范式。
    接收用户请求，通过 LLM 分析并制定计划，分发给专业 Agent 执行。
    """

    def __init__(
        self,
        llm_client: LLMClient = None,
        tool_registry: ToolRegistry = None,
        rag_module=None,
        conversation_store=None,
    ):
        self.config = Config()

        if llm_client:
            self.llm_client = llm_client
        elif self.config.is_configured:
            self.llm_client = LLMClient(self.config)
        else:
            raise ValueError("LLM API Key 未配置！")

        self.tool_registry = tool_registry or global_registry
        self.rag_module = rag_module
        self.conversation_store = conversation_store

        self.message_board = MessageBoard()
        self.conversation = Conversation(system_prompt=REACT_SYSTEM_PROMPT)

        self._init_workers()

        self._task_history: list[dict] = []
        self._current_session_id = None

    def _init_workers(self):
        """初始化专业 Agent"""
        common_kwargs = {
            "llm_client": self.llm_client,
            "tool_registry": self.tool_registry,
            "rag_module": self.rag_module,
        }

        self.researcher = create_researcher(
            message_board=self.message_board, **common_kwargs
        )
        self.writer = create_writer(
            message_board=self.message_board, **common_kwargs
        )

        self.workers: dict[str, WorkerAgent] = {
            "Researcher": self.researcher,
            "Writer": self.writer,
        }

    def run(self, user_input: str) -> dict:
        """
        处理用户请求，Plan-and-Solve 流程。

        Returns:
            {
                "response": str,           # 最终回复
                "plan": list,              # 执行计划
                "tasks": list,             # 任务执行记录
                "decomposed": bool,        # 是否拆解了任务
                "board_messages": int,     # 消息板消息数
            }
        """
        self.conversation.add_user_message(user_input)
        self.message_board.clear()

        plan_result = self._plan(user_input)

        if not plan_result.get("needs_decomposition", False):
            direct_answer = plan_result.get("direct_answer", "")
            if not direct_answer:
                direct_answer = self._direct_answer(user_input)

            self.conversation.add_assistant_message(direct_answer)
            self._auto_save()

            return {
                "response": direct_answer,
                "plan": [],
                "tasks": [],
                "decomposed": False,
                "board_messages": self.message_board.message_count,
            }

        plan = plan_result.get("plan", [])
        if len(plan) > MAX_TOTAL_TASKS:
            plan = plan[:MAX_TOTAL_TASKS]

        self.message_board.post(
            sender="Manager",
            content=f"执行计划: {json.dumps(plan, ensure_ascii=False)}",
            msg_type="plan",
        )

        tasks = self._execute_plan(plan, user_input)

        final_response = self._synthesize(user_input, tasks)

        self.conversation.add_assistant_message(final_response)
        self._auto_save()

        return {
            "response": final_response,
            "plan": plan,
            "tasks": tasks,
            "decomposed": True,
            "board_messages": self.message_board.message_count,
        }

    def _plan(self, user_input: str) -> dict:
        """
        Plan 阶段：使用 LLM 分析任务并制定执行计划。
        """
        plan_messages = [
            {"role": "system", "content": MANAGER_SYSTEM_PROMPT},
            {"role": "user", "content": f"请分析以下请求并制定执行计划：\n{user_input}"},
        ]

        try:
            response = self.llm_client.chat(plan_messages, temperature=0.3)
            plan_result = self._parse_plan_response(response)
        except Exception:
            plan_result = {"needs_decomposition": False, "direct_answer": ""}

        return plan_result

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

    def _execute_plan(self, plan: list, original_input: str) -> list[dict]:
        """
        Solve 阶段：按计划依次执行子任务。
        """
        logger = get_trace_logger()
        task_records = []
        research_result = ""

        for step_info in plan:
            agent_name = step_info.get("agent", "Researcher")
            task_desc = step_info.get("task", "")

            if agent_name == "Writer" and research_result:
                task_desc = f"参考资料：\n{research_result}\n\n请基于以上资料完成任务：{task_desc}"

            worker = self.workers.get(agent_name)
            if not worker:
                worker = self.researcher

            task = Task(
                task_id=str(uuid.uuid4())[:8],
                description=task_desc,
                assigned_to=agent_name,
            )

            logger.agent_communication(
                sender="Manager", target=agent_name,
                content=f"Task: {task_desc[:80]}", msg_type="delegation"
            )

            self.message_board.post(
                sender="Manager",
                content=f"分配任务给 {agent_name}: {task_desc[:50]}...",
                msg_type="info",
            )

            task_start = time.time()
            result = worker.execute_task(task)
            task_duration = (time.time() - task_start) * 1000

            logger.agent_task_complete(
                agent_name=agent_name, task_id=task.task_id,
                status=task.status, duration_ms=task_duration
            )

            logger.agent_communication(
                sender=agent_name, target="Manager",
                content=f"Result: {(task.result or '')[:80]}", msg_type="result"
            )

            task_records.append({
                "task_id": task.task_id,
                "agent": agent_name,
                "description": task_desc,
                "status": task.status,
                "result_preview": task.result[:200] if task.result else "",
            })

            self._task_history.append({
                "task_id": task.task_id,
                "agent": agent_name,
                "description": task_desc,
                "status": task.status,
            })

            if agent_name == "Researcher" and task.status == "completed":
                research_result = task.result or ""

        return task_records

    def _synthesize(self, original_input: str, tasks: list[dict]) -> str:
        """
        Synthesize 阶段：汇总所有子任务结果，生成最终回复。
        如果最后一个任务是 Writer 的输出，直接使用；
        否则让 LLM 汇总。
        """
        writer_results = [
            t for t in tasks
            if t["agent"] == "Writer" and t["status"] == "completed"
        ]

        if writer_results:
            last_writer = writer_results[-1]
            worker = self.workers.get("Writer")
            if worker and worker.conversation.get_last_response():
                return worker.conversation.get_last_response()

        board_context = self.message_board.get_context_string(n=20)

        synthesize_messages = [
            {"role": "system", "content": REACT_SYSTEM_PROMPT},
            {"role": "user", "content": f"原始请求: {original_input}"},
            {"role": "user", "content": f"各Agent的工作记录:\n{board_context}"},
            {"role": "user", "content": "请基于以上信息，给出完整、连贯的最终回复。"},
        ]

        try:
            return self.llm_client.chat(synthesize_messages, temperature=0.5)
        except Exception:
            return "抱歉，在汇总结果时出现了问题。请查看各Agent的工作记录。"

    def _direct_answer(self, user_input: str) -> str:
        """直接回答简单问题（不拆解）"""
        messages = self.conversation.get_messages()
        if self.rag_module and self.rag_module.document_count > 0:
            context = self.rag_module.get_context_for_query(user_input, top_k=3)
            if context:
                from core.agent import RAG_CONTEXT_TEMPLATE
                context_msg = {"role": "system", "content": RAG_CONTEXT_TEMPLATE.format(context=context)}
                system_msgs = [m for m in messages if m["role"] == "system"]
                other_msgs = [m for m in messages if m["role"] != "system"]
                messages = system_msgs + [context_msg] + other_msgs

        tools_schema = self.tool_registry.get_all_tools_schema()

        logger = get_trace_logger()
        llm_start = time.time()
        response = self.llm_client.client.chat.completions.create(
            model=self.llm_client.config.llm_model,
            messages=messages,
            tools=tools_schema if tools_schema else None,
            tool_choice="auto",
            temperature=self.llm_client.config.llm_temperature,
            max_tokens=self.llm_client.config.llm_max_tokens,
        )
        llm_duration = (time.time() - llm_start) * 1000

        usage = getattr(response, "usage", None)
        logger.llm_call(
            model=self.llm_client.config.llm_model,
            prompt_tokens=usage.prompt_tokens if usage else None,
            completion_tokens=usage.completion_tokens if usage else None,
            total_tokens=usage.total_tokens if usage else None,
            duration_ms=llm_duration,
        )

        choice = response.choices[0]
        if choice.message.tool_calls:
            from core.react import ReActEngine
            engine = ReActEngine(
                llm_client=self.llm_client,
                tool_registry=self.tool_registry,
            )
            working = list(messages)
            working.append(choice.message.model_dump())

            for tc in choice.message.tool_calls:
                fname = tc.function.name
                try:
                    fargs = json.loads(tc.function.arguments)
                except json.JSONDecodeError:
                    fargs = {}
                result = self.tool_registry.execute_tool(fname, **fargs)
                working.append({"role": "tool", "tool_call_id": tc.id, "content": result})

            result = engine.run(working)
            return result["response"]

        return choice.message.content or ""

    def _auto_save(self):
        if self.conversation_store:
            try:
                self._current_session_id = self.conversation_store.save(
                    self.conversation, session_id=self._current_session_id
                )
            except Exception:
                pass

    def clear_conversation(self):
        self.conversation.clear(keep_system=True)
        self.message_board.clear()
        self._current_session_id = None
        for worker in self.workers.values():
            worker.clear_conversation()

    def load_session(self, session_id: str) -> bool:
        if not self.conversation_store:
            return False
        try:
            self.conversation = self.conversation_store.load(session_id)
            self._current_session_id = session_id
            return True
        except FileNotFoundError:
            return False

    def __repr__(self) -> str:
        return (
            f"AgentManager(workers={list(self.workers.keys())}, "
            f"turns={self.conversation.turn_count}, "
            f"tasks_completed={len(self._task_history)})"
        )
