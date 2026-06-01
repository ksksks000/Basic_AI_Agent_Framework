# AI Agent Framework

从零搭建的生产级模块化 AI Agent 框架 —— 从单 Agent 对话到多智能体协作，集成 RAG 知识库、工具调用、插件系统、全链路日志与 Docker 部署。

---

## 项目架构

```
ai-agent-framework/
├── main.py                  # 入口文件（CLI / Web UI）
├── requirements.txt         # Python 依赖
├── Dockerfile               # 容器构建
├── docker-compose.yml       # 一键部署
├── .env.example             # API 配置模板
├── .gitignore
│
├── core/                    # 核心引擎
│   ├── config.py            # 单例配置（读取 .env）
│   ├── llm_client.py        # OpenAI SDK 封装（流式/非流式）
│   ├── conversation.py      # 消息列表管理
│   ├── agent.py             # Agent（RAG 注入 + 上下文裁剪）
│   └── react.py             # ReAct 引擎（思考→行动→观察）
│
├── tools/                   # 工具系统
│   ├── registry.py          # @tool 装饰器 + 工具注册中心 + JSON Schema
│   └── builtins/            # 3 个内置工具
│       ├── time_tool.py     # 获取当前时间
│       ├── calculator.py    # 计算器（数学表达式）
│       └── web_search.py    # 网络搜索（模拟）
│
├── memory/                  # 记忆与知识
│   ├── conversation_store.py # 对话历史持久化（JSON）
│   └── rag.py               # RAG 模块（切片、向量化、检索）
│
├── agents/                  # 多智能体系统
│   ├── base.py              # Task、MessageBoard、WorkerAgent
│   ├── researcher.py        # 研究员 Agent（信息搜索）
│   ├── writer.py            # 写作员 Agent（内容生成）
│   └── manager.py           # AgentManager（Plan-and-Solve 调度）
│
├── plugins/                 # 动态插件系统
│   ├── __init__.py          # 插件加载器（自动扫描并注册）
│   ├── translator.py        # 翻译插件
│   └── password_gen.py      # 密码生成器插件
│
├── ui/                      # Web 界面
│   └── app.py               # Gradio 6.x 聊天界面（温馨治愈系主题，全屏自适应）
│
├── utils/                   # 工具模块
│   └── logger.py            # TraceLogger（JSONL + 控制台，全链路追踪）
│
├── data/                    # 运行时数据（已 gitignore）
│   ├── knowledge/           # RAG 知识库文档
│   │   ├── ai_intro.txt
│   │   ├── python.txt
│   │   └── react_rag.txt
│   ├── conversations/       # 保存的对话会话（JSON）
│   └── chroma_db/           # ChromaDB 向量数据库
│
├── logs/                    # 追踪日志（已 gitignore）
│   └── trace_YYYYMMDD.jsonl
│
├── tests/                   # 测试套件（136 个测试）
│   ├── test_level1.py       # Level 1：16 个测试
│   ├── test_level2.py       # Level 2：29 个测试
│   ├── test_level3.py       # Level 3：31 个测试
│   ├── test_level4.py       # Level 4：18 个测试
│   ├── test_level4_integration.py  # Level 4 集成测试：4 个场景
│   └── test_level5.py       # Level 5：42 个测试
│
└── docs/                    # 各阶段文档
    ├── level1/              # 操作手册 / 检测报告 / 测试脚本
    ├── level2/
    ├── level3/
    ├── level4/
    └── level5/
```

---

## 功能演进

| 阶段 | 功能 | 核心概念 |
|------|------|---------|
| Level 1 | 单 Agent 对话 | LLM API 封装、对话管理、CLI 交互循环 |
| Level 2 | 工具调用 Agent | ReAct 范式、`@tool` 装饰器、工具注册中心、3 个内置工具 |
| Level 3 | 记忆 + RAG | 对话持久化、文档切片、向量检索、上下文注入 |
| Level 4 | 多智能体框架 | Plan-and-Solve、AgentManager、Researcher/Writer、消息板、死循环防护 |
| Level 5 | 生产级框架 | Gradio Web UI、TraceLogger 日志、插件系统、Docker 部署、流式输出 |

---

## 快速开始

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

### 2. 配置 API Key

```bash
cp .env.example .env
# 编辑 .env，填入你的 LLM_API_KEY
```

`.env` 配置项：

| 变量 | 说明 | 默认值 |
|------|------|--------|
| `LLM_API_KEY` | LLM API 密钥（必填） | — |
| `LLM_BASE_URL` | API 接口地址 | `https://api.deepseek.com` |
| `LLM_MODEL` | 模型名称 | `deepseek-chat` |
| `LLM_TEMPERATURE` | 采样温度 | `0.7` |
| `LLM_MAX_TOKENS` | 最大输出 Token 数 | `2048` |

兼容所有 OpenAI 兼容接口（DeepSeek、OpenAI、Moonshot 等），只需修改 `LLM_BASE_URL` 和 `LLM_MODEL`。

### 3. 运行

**CLI 模式：**
```bash
python main.py
```

**Web UI 模式：**
```bash
python main.py --web
# 浏览器打开 http://localhost:7860
```

---

## CLI 命令

| 命令 | 说明 |
|------|------|
| `/info` | 查看当前配置 |
| `/tools` | 列出可用工具 |
| `/plugins` | 列出已加载插件 |
| `/plugins reload` | 重新加载插件 |
| `/rag` | 查看 RAG 状态 |
| `/import <路径>` | 导入文档到知识库 |
| `/sessions` | 列出历史会话 |
| `/load <id>` | 加载历史会话 |
| `/stream` | 切换流式输出 |
| `/speed <毫秒>` | 设置流式速度（0-100ms/字符） |
| `/trace` | 查看任务历史 |
| `/board` | 查看消息板 |
| `/clear` | 清空当前对话 |
| `/quit` | 退出程序 |

---

## 插件开发

在 `plugins/` 目录下创建 `.py` 文件即可：

```python
# plugins/my_plugin.py
from tools.registry import tool

@tool(description="描述你的工具功能")
def my_tool(param1: str, param2: int = 10) -> str:
    """给 LLM 看的详细说明。"""
    return f"结果: {param1} - {param2}"
```

重启程序或在 CLI 中输入 `/plugins reload`，工具即自动注册，所有 Agent 均可调用。

**开发规范：**
- 必须使用 `@tool` 装饰器
- 参数必须有类型注解（`str`、`int`、`float`、`bool`）
- 返回值必须是 `str`
- 文件名不能以 `_` 开头

---

## 可观测性（TraceLogger）

所有操作同时记录到控制台和 `logs/trace_YYYYMMDD.jsonl`：

| 追踪类型 | 记录内容 |
|----------|---------|
| `agent_communication` | Agent 间通信（发送方、接收方、内容） |
| `agent_task_start` | 任务分配（Agent、任务ID、描述） |
| `agent_task_complete` | 任务结果（Agent、任务ID、状态、耗时） |
| `llm_call` | LLM API 调用（模型、Token 数、耗时） |
| `tool_execution` | 工具执行（名称、参数、结果、耗时） |
| `rag_retrieval` | 知识检索（查询、结果数、耗时） |
| `plugin_loaded` | 插件加载（名称、路径） |
| `plugin_error` | 插件错误（名称、错误信息） |
| `system_event` | 系统事件（启动、关闭等） |
| `error` | 错误（消息、详情） |

**查询日志：**
```bash
# 查看今天的追踪日志
cat logs/trace_$(date +%Y%m%d).jsonl

# 筛选 Agent 通信记录
cat logs/trace_*.jsonl | python -c "
import sys, json
for line in sys.stdin:
    e = json.loads(line)
    if e.get('trace_type') == 'agent_communication':
        print(f\"{e.get('agent_name')} -> {e.get('target_agent')}: {e.get('message')}\")
"
```

---

## Docker 部署

```bash
# 构建并启动
docker-compose up -d --build

# 查看日志
docker-compose logs -f

# 停止
docker-compose down
```

容器说明：
- 在 `7860` 端口运行 Web UI
- 从 `.env` 读取 API 配置
- `./data` 持久化数据，`./logs` 持久化日志
- `./plugins` 目录可热更新插件

---

## 测试

```bash
# 运行全部测试
python -m pytest tests/ -v

# 运行指定阶段
python -m pytest tests/test_level3.py -v

# 忽略警告运行
python -m pytest tests/ -v -W ignore::DeprecationWarning
```

**测试覆盖：** 136 个测试用例，覆盖 Level 1-5 全部功能 + 集成场景。

---

## 技术栈

| 组件 | 技术 |
|------|------|
| LLM API | OpenAI Python SDK（兼容 DeepSeek 等） |
| 向量数据库 | ChromaDB（内置 hash 嵌入函数，支持离线使用） |
| Web 界面 | Gradio 6.x |
| 日志系统 | Python `logging` + 自定义 JSONL 格式化器 |
| 配置管理 | `python-dotenv` |
| 容器化 | Docker + docker-compose |

---

## 项目演进图

```
Level 1 ── 单 Agent 对话
  │           LLM API 封装 + 对话管理 + CLI
  │
Level 2 ── 工具调用 Agent
  │           ReAct 引擎 + @tool 装饰器 + 3 个内置工具
  │
Level 3 ── 记忆 + RAG Agent
  │           对话持久化 + ChromaDB + 文档检索
  │
Level 4 ── 多智能体框架
  │           Plan-and-Solve + Manager/Researcher/Writer + 消息板
  │
Level 5 ── 生产级框架
              Gradio UI + TraceLogger + 插件系统 + Docker
```

---

## 许可证

本项目仅用于教学目的。
