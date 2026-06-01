# Level 4 操作手册 — Multi-Agent Framework

## 一、本阶段新增功能

| 功能 | 文件 | 说明 |
|------|------|------|
| 任务定义 | `agents/base.py` (Task) | 子任务数据结构，支持状态管理 |
| 消息板 | `agents/base.py` (MessageBoard) | Agent 间通信枢纽，发布/订阅模式 |
| Worker Agent | `agents/base.py` (WorkerAgent) | 工作Agent基类，集成消息板通信 |
| Researcher | `agents/researcher.py` | 信息搜索和调研Agent |
| Writer | `agents/writer.py` | 内容创作Agent |
| Agent Manager | `agents/manager.py` | Plan-and-Solve 多智能体调度中心 |
| CLI 重构 | `main.py` | 集成 Multi-Agent，新增 /board /trace 命令 |
| 流式输出 | `main.py` | /stream 切换，/speed 控制速度 |

---

## 二、核心代码原理解析 — 多智能体调度逻辑

### 2.1 Plan-and-Solve 范式

```
用户: "帮我写一篇关于AI的短文"
    │
    ▼
┌─ Plan 阶段 ──────────────────────────────────────────┐
│  Manager 调用 LLM 分析任务，生成 JSON 计划：          │
│  {                                                    │
│    "needs_decomposition": true,                       │
│    "plan": [                                          │
│      {"step":1, "agent":"Researcher",                 │
│       "task":"搜索AI的发展历史和核心概念"},            │
│      {"step":2, "agent":"Writer",                     │
│       "task":"基于搜索结果写一篇关于AI的短文"}         │
│    ]                                                  │
│  }                                                    │
└──────────────────────┬───────────────────────────────┘
                       │
                       ▼
┌─ Solve 阶段 ─────────────────────────────────────────┐
│  Step 1: Researcher 执行搜索任务                      │
│    → 使用 web_search / RAG 搜索信息                   │
│    → 结果发布到 MessageBoard                          │
│                                                       │
│  Step 2: Writer 基于研究结果创作                      │
│    → 接收 Researcher 的结果作为参考资料                │
│    → 生成文章                                         │
│    → 结果发布到 MessageBoard                          │
└──────────────────────┬───────────────────────────────┘
                       │
                       ▼
┌─ Synthesize 阶段 ────────────────────────────────────┐
│  Manager 汇总所有 Agent 的输出                        │
│  → 如果 Writer 已输出完整文章，直接使用               │
│  → 否则让 LLM 汇总 MessageBoard 上的所有结果         │
│  → 生成最终回复给用户                                 │
└──────────────────────────────────────────────────────┘
```

### 2.2 MessageBoard — Agent 通信机制

```python
# Manager 发布计划
board.post("Manager", "执行计划: ...", msg_type="plan")

# Researcher 发布搜索结果
board.post("Researcher", "AI发展历史：...", msg_type="task_result")

# Writer 读取 Researcher 的结果
research_msgs = board.get_messages(sender="Researcher", msg_type="task_result")

# 获取完整上下文
context = board.get_context_string()
```

### 2.3 死循环防护

```python
MAX_TASK_DEPTH = 3       # 最大任务深度
MAX_TOTAL_TASKS = 10     # 最大总任务数
```

- 计划中的子任务数量被限制为 MAX_TOTAL_TASKS
- Worker Agent 的 ReAct 循环有 max_iterations 限制
- Manager 不会递归调用自身，不存在 Agent 间互相分发的可能

---

## 三、如何运行与测试

### 3.1 运行 CLI

```bash
python main.py
```

### 3.2 测试多智能体协作

| 测试问题 | 预期行为 |
|----------|----------|
| "帮我写一篇关于AI的短文" | Manager 拆解 → Researcher 搜索 → Writer 创作 |
| "搜索一下 Python 的特点" | Manager 判断 → Researcher 搜索 |
| "你好" | Manager 判断简单问题 → 直接回答 |

### 3.3 CLI 命令

| 命令 | 功能 |
|------|------|
| `/board` | 查看消息板内容 |
| `/trace` | 查看任务执行历史 |
| `/stream` | 切换流式/非流式输出 |
| `/speed N` | 设置流式输出速度 (0-100ms) |

### 3.4 运行测试

```bash
python -m pytest tests/test_level4.py -v
python -m pytest tests/ -v
```

---

## 四、Level 4 架构图

```
┌──────────────────────────────────────────────────────┐
│                      main.py                         │
│                  ┌──────────────┐                     │
│                  │  User Query  │                     │
│                  └──────┬───────┘                     │
│                         │                             │
│          ┌──────────────▼──────────────┐              │
│          │       AgentManager          │              │
│          │  1. Plan (LLM 分析任务)     │              │
│          │  2. Solve (分发子任务)      │              │
│          │  3. Synthesize (汇总结果)   │              │
│          └──────┬──────────┬───────────┘              │
│                 │          │                          │
│      ┌──────────▼──┐  ┌───▼──────────┐               │
│      │  Researcher  │  │    Writer     │              │
│      │ web_search   │  │ LLM generate  │              │
│      │ RAG retrieve │  │ Structured    │              │
│      │ calculator   │  │   writing     │              │
│      └──────┬───────┘  └───┬───────────┘              │
│             │              │                          │
│      ┌──────▼──────────────▼──────┐                   │
│      │     Shared MessageBoard    │                   │
│      └────────────────────────────┘                   │
└──────────────────────────────────────────────────────┘
```
