# Level 2 操作手册 — Tool Calling Agent

## 一、本阶段新增功能

| 功能 | 文件 | 说明 |
|------|------|------|
| 工具注册中心 | `tools/registry.py` | 装饰器注册、JSON Schema 自动生成、统一调用接口 |
| 时间工具 | `tools/builtins/time_tool.py` | 获取当前日期时间，支持自定义格式 |
| 计算器工具 | `tools/builtins/calculator.py` | 数学表达式求值，含安全校验 |
| 搜索工具 | `tools/builtins/web_search.py` | 模拟网络搜索，本地知识库检索 |
| ReAct 引擎 | `core/react.py` | Thought-Action-Observation 循环，基于 Function Calling |
| Agent 基类 | `core/agent.py` | 整合 LLM + Conversation + ReAct + ToolRegistry |
| CLI 重构 | `main.py` | 集成 Agent，新增 /tools /trace 命令 |

---

## 二、核心代码原理解析 — ReAct 流程

### 2.1 什么是 ReAct？

ReAct（Reasoning + Acting）是一种让 LLM 交替进行**推理**和**行动**的范式：

```
用户提问: "现在几点了？北京天气如何？"
    │
    ▼
┌─ Thought ──────────────────────────────────────┐
│  LLM 思考：用户问了两个问题，需要分别获取时间和天气 │
└────────────────────┬───────────────────────────┘
                     │
                     ▼
┌─ Action ───────────────────────────────────────┐
│  LLM 决定调用工具：get_current_time()           │
└────────────────────┬───────────────────────────┘
                     │
                     ▼
┌─ Observation ──────────────────────────────────┐
│  工具返回：2024-01-15 14:30:00                  │
└────────────────────┬───────────────────────────┘
                     │
                     ▼
┌─ Thought ──────────────────────────────────────┐
│  LLM 思考：已获取时间，还需搜索天气信息          │
└────────────────────┬───────────────────────────┘
                     │
                     ▼
┌─ Action ───────────────────────────────────────┐
│  LLM 决定调用工具：web_search(query="天气")      │
└────────────────────┬───────────────────────────┘
                     │
                     ▼
┌─ Observation ──────────────────────────────────┐
│  工具返回：北京 晴 25°C，上海 多云 22°C...      │
└────────────────────┬───────────────────────────┘
                     │
                     ▼
┌─ Final Answer ─────────────────────────────────┐
│  现在是 2024-01-15 14:30:00，北京天气晴，25°C   │
└────────────────────────────────────────────────┘
```

### 2.2 ToolRegistry — 装饰器注册机制

```python
# 注册新工具只需两步：
@tool(description="获取当前时间")
def get_current_time(format: str = "%Y-%m-%d %H:%M:%S") -> str:
    return datetime.now().strftime(format)
```

**自动完成的工作**：
1. 从函数签名自动生成 JSON Schema（参数名、类型、默认值、必填项）
2. 生成 OpenAI Function Calling 格式的工具描述
3. 注册到全局 ToolRegistry，Agent 自动可用

### 2.3 ReActEngine — 核心循环

```python
for i in range(max_iterations):
    # 1. 调用 LLM，传入 tools 参数
    response = client.chat.completions.create(
        messages=working_messages,
        tools=tools_schema,        # 告诉 LLM 可用工具
        tool_choice="auto",        # LLM 自主决定是否调用
    )

    # 2. 检查 LLM 是否决定调用工具
    if response.tool_calls:
        # 3. 执行工具，将结果回注消息列表
        for tool_call in response.tool_calls:
            result = registry.execute_tool(name, **args)
            messages.append({"role": "tool", "content": result})
    else:
        # 4. LLM 给出最终答案，退出循环
        return response.content
```

**关键设计**：
- 使用 OpenAI Function Calling API，LLM 自主决定调用哪个工具
- 工具结果通过 `role: "tool"` 消息回注，LLM 可以看到执行结果
- 最大迭代次数防止死循环（默认 5 次）
- 完整的 trace 记录，可通过 `/trace` 命令查看

### 2.4 工具安全机制

```python
# calculator.py — 表达式安全校验
allowed_chars = set("0123456789+-*/().% ")
if not all(c in allowed_chars for c in expression):
    return f"[Error] 表达式包含不允许的字符"
```

- `calculator` 使用白名单字符过滤，防止代码注入
- `web_search` 使用本地模拟数据，不涉及真实网络请求
- `ToolDefinition.execute()` 捕获所有异常，确保工具错误不会导致 Agent 崩溃

---

## 三、如何运行与测试

### 3.1 运行 CLI

```bash
python main.py
```

### 3.2 测试工具调用

在 CLI 中输入以下问题来测试工具调用：

| 测试问题 | 预期调用的工具 |
|----------|---------------|
| "现在几点了？" | `get_current_time` |
| "123 * 456 等于多少？" | `calculator` |
| "搜索一下 AI 是什么" | `web_search` |
| "现在几点？帮我算一下 25 * 4" | 两个工具依次调用 |

### 3.3 CLI 命令

| 命令 | 功能 |
|------|------|
| `/tools` | 列出所有可用工具 |
| `/trace` | 查看最近一次 ReAct 执行轨迹 |
| `/clear` | 清空对话历史 |
| `/info` | 查看配置和 Agent 状态 |
| `/quit` | 退出程序 |

### 3.4 运行测试

```bash
python -m pytest tests/test_level2.py -v
python -m pytest tests/ -v    # 运行全部测试
```

---

## 四、如何扩展新工具

只需 3 步即可添加新工具：

### 步骤 1：创建工具文件

在 `tools/builtins/` 下新建 Python 文件：

```python
# tools/builtins/my_tool.py
from tools.registry import tool

@tool(description="你的工具描述")
def my_tool(param1: str, param2: int = 10) -> str:
    """工具函数实现"""
    return f"结果: {param1} - {param2}"
```

### 步骤 2：在 `tools/builtins/__init__.py` 中导入

```python
from tools.builtins.my_tool import my_tool
```

### 步骤 3：完成！

Agent 启动时自动加载，无需修改任何其他代码。

---

## 五、Level 2 架构图

```
┌──────────────────────────────────────────────────────────┐
│                       main.py                            │
│                   ┌─────────────┐                        │
│                   │  Agent.run  │                        │
│                   └──────┬──────┘                        │
│                          │                               │
│           ┌──────────────▼──────────────┐                │
│           │       ReActEngine           │                │
│           │  Loop (max 5 iterations):   │                │
│           │    LLM → tool_calls?        │                │
│           │      YES → execute tool     │──── ToolReg    │
│           │      NO  → return answer    │     ┌───────┐ │
│           └─────────────────────────────┘     │time   │ │
│                                               │calc   │ │
│           ┌─────────────────────────┐         │search │ │
│           │     Conversation        │         └───────┘ │
│           │  system + user + asst   │                   │
│           │  + tool call messages   │                   │
│           └─────────────────────────┘                   │
│                          │                               │
│           ┌──────────────▼──────────────┐                │
│           │        LLMClient            │                │
│           │  OpenAI SDK + Function Call  │                │
│           └─────────────────────────────┘                │
└──────────────────────────────────────────────────────────┘
```
