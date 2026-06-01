"""
ReAct 推理引擎：实现 Thought → Action → Observation 循环。
利用 OpenAI Function Calling 机制，让 LLM 自主决定何时调用工具。
核心流程：
  1. 将用户问题 + 可用工具 Schema 发送给 LLM
  2. LLM 返回 tool_calls 或纯文本回复
  3. 若有 tool_calls，执行对应工具，将结果回注到消息列表
  4. 重复步骤 1-3，直到 LLM 不再调用工具（给出最终答案）
  5. 设置最大迭代次数防止死循环
"""

import json
import time
from core.llm_client import LLMClient
from tools.registry import ToolRegistry
from utils.logger import get_trace_logger


REACT_SYSTEM_PROMPT = """你是一个智能助手，可以通过调用工具来辅助回答问题。

你的工作方式遵循 ReAct 范式：
1. **Thought（思考）**：分析用户问题，判断是否需要使用工具
2. **Action（行动）**：如果需要，调用合适的工具获取信息
3. **Observation（观察）**：分析工具返回的结果
4. 重复以上步骤，直到你有足够信息给出最终答案

重要规则：
- 只在确实需要时才调用工具
- 如果问题可以直接回答，直接给出答案
- 使用工具后，基于工具结果进行推理，不要编造信息
- 每次只调用一个工具（如果需要多个工具，分步调用）
"""


class ReActEngine:
    """
    ReAct 推理引擎，驱动 Thought-Action-Observation 循环。
    基于 OpenAI Function Calling API 实现，LLM 自主决定工具调用。
    """

    def __init__(
        self,
        llm_client: LLMClient,
        tool_registry: ToolRegistry,
        max_iterations: int = 5,
    ):
        self.llm_client = llm_client
        self.tool_registry = tool_registry
        self.max_iterations = max_iterations

    def run(self, messages: list[dict], stream: bool = False) -> dict:
        """
        执行 ReAct 循环，返回最终结果和执行轨迹。

        Args:
            messages: 对话消息列表
            stream: 是否流式输出最终回复

        Returns:
            {
                "response": str,          # 最终回复文本
                "iterations": int,        # 实际迭代次数
                "tool_calls": list,       # 工具调用记录
                "trace": list,            # 完整执行轨迹
            }
        """
        tools_schema = self.tool_registry.get_all_tools_schema()
        tool_calls_log = []
        trace = []
        iterations = 0
        logger = get_trace_logger()

        working_messages = list(messages)

        for i in range(self.max_iterations):
            iterations = i + 1

            llm_start = time.time()
            response = self.llm_client.client.chat.completions.create(
                model=self.llm_client.config.llm_model,
                messages=working_messages,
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
            assistant_message = choice.message

            if assistant_message.tool_calls:
                working_messages.append(assistant_message.model_dump())

                for tool_call in assistant_message.tool_calls:
                    function_name = tool_call.function.name
                    try:
                        function_args = json.loads(tool_call.function.arguments)
                    except json.JSONDecodeError:
                        function_args = {}

                    trace.append({
                        "iteration": iterations,
                        "type": "action",
                        "tool": function_name,
                        "args": function_args,
                    })

                    tool_start = time.time()
                    tool_result = self.tool_registry.execute_tool(
                        function_name, **function_args
                    )
                    tool_duration = (time.time() - tool_start) * 1000

                    logger.tool_execution(
                        tool_name=function_name,
                        tool_args=function_args,
                        tool_result=tool_result,
                        duration_ms=tool_duration,
                    )

                    tool_calls_log.append({
                        "tool": function_name,
                        "args": function_args,
                        "result": tool_result,
                    })

                    trace.append({
                        "iteration": iterations,
                        "type": "observation",
                        "tool": function_name,
                        "result": tool_result,
                    })

                    working_messages.append({
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "content": tool_result,
                    })
            else:
                final_response = assistant_message.content or ""

                trace.append({
                    "iteration": iterations,
                    "type": "final_answer",
                    "content": final_response,
                })

                return {
                    "response": final_response,
                    "iterations": iterations,
                    "tool_calls": tool_calls_log,
                    "trace": trace,
                }

        final_message = "抱歉，我在处理你的请求时达到了最大迭代次数限制。以下是我目前收集到的信息：\n"
        if tool_calls_log:
            for call in tool_calls_log:
                final_message += f"- 调用 {call['tool']}({call['args']}): {call['result']}\n"

        trace.append({
            "iteration": iterations,
            "type": "max_iterations_reached",
            "content": final_message,
        })

        return {
            "response": final_message,
            "iterations": iterations,
            "tool_calls": tool_calls_log,
            "trace": trace,
        }
