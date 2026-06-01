# Level 5 操作手册：生产级 Agent Framework

---

## 一、本阶段新增功能概览

Level 5 是整个项目的最终交付阶段，目标是将框架从"可用"提升到"生产级"。新增功能如下：

| 功能模块 | 说明 | 对应文件 |
|---------|------|---------|
| 生产级日志系统 | 全链路 Trace 记录，JSONL 格式持久化 | `utils/logger.py` |
| Gradio Web UI | 美观的聊天界面，支持多 Agent 可视化 | `ui/app.py` |
| 插件动态加载 | 自动扫描 `plugins/` 目录，注册为技能 | `plugins/__init__.py` |
| 内置插件 | 翻译器、密码生成器 | `plugins/translator.py`, `plugins/password_gen.py` |
| Docker 部署 | 一键容器化部署 | `Dockerfile`, `docker-compose.yml` |
| CLI 增强 | 流式输出、速度控制、插件管理命令 | `main.py` |

---

## 二、架构说明与架构图

### 2.1 Level 5 整体架构图

```
+================================================================+
|                    AI Agent Framework v5.0                      |
+================================================================+
|                                                                 |
|  +------------------+    +------------------+                   |
|  |   CLI Mode       |    |   Web UI (Gradio)|                   |
|  |   main.py        |    |   ui/app.py      |                   |
|  |   - Stream Output|    |   - Chat Interface                  |
|  |   - Speed Control|    |   - System Info  |                   |
|  +--------+---------+    +--------+---------+                   |
|           |                       |                             |
|           +-----------+-----------+                             |
|                       |                                         |
|           +-----------v-----------+                             |
|           |   AgentManager        |                             |
|           |   (Plan-and-Solve)    |                             |
|           |   agents/manager.py   |                             |
|           +---+------+------+----+                             |
|               |      |      |                                   |
|      +--------v+  +--v---+  +v--------+                        |
|      |Researcher|  |Writer|  |...More  |                        |
|      |  Agent   |  |Agent |  |  Agents |                        |
|      +----+-----+  +--+---+  +---------+                        |
|           |           |                                         |
|  +--------v-----------v--------+                               |
|  |       Core Engine           |                               |
|  |  +----------+ +----------+  |                               |
|  |  |ReAct     | |LLMClient |  |                               |
|  |  |Engine    | |(OpenAI)  |  |                               |
|  |  +----------+ +----------+  |                               |
|  |  +----------+ +----------+  |                               |
|  |  |Conversation| |Config  |  |                               |
|  |  +----------+ +----------+  |                               |
|  +-----------------------------+                               |
|           |           |                                         |
|  +--------v-----------v--------+                               |
|  |   Tool Registry + Plugins   |                               |
|  |  +----------+ +-----------+ |                               |
|  |  |Built-in  | |Dynamic    | |                               |
|  |  |Tools(3)  | |Plugins(N) | |                               |
|  |  +----------+ +-----------+ |                               |
|  +-----------------------------+                               |
|           |           |                                         |
|  +--------v-----------v--------+                               |
|  |   Memory Layer              |                               |
|  |  +----------+ +-----------+ |                               |
|  |  |Conversation| |RAG Module| |                               |
|  |  |Store(JSON)| |(chromadb) | |                               |
|  |  +----------+ +-----------+ |                               |
|  +-----------------------------+                               |
|                       |                                         |
|  +--------------------v----------------+                       |
|  |   Observability (TraceLogger)       |                       |
|  |   - Agent Communication Trace       |                       |
|  |   - LLM Call Trace (Token/Duration) |                       |
|  |   - Tool Execution Trace            |                       |
|  |   - RAG Retrieval Trace             |                       |
|  |   - Plugin Lifecycle Trace          |                       |
|  |   - System Event Trace              |                       |
|  |   Output: Console + JSONL File      |                       |
|  +-------------------------------------+                       |
|                                                                 |
+================================================================+
|  Docker: Dockerfile + docker-compose.yml                        |
|  Volumes: ./data, ./logs, ./plugins                             |
|  Port: 7860                                                     |
+================================================================+
```

### 2.2 日志系统数据流

```
用户请求
  |
  v
[Manager.run()] ──── logger.system_event("Request received")
  |
  v
[Manager._plan()] ──── logger.llm_call(model, tokens, duration)
  |
  v
[Manager._execute_plan()]
  ├── logger.agent_communication(Manager→Researcher, "delegation")
  ├── [Researcher.execute_task()]
  │     ├── logger.llm_call(...)
  │     ├── logger.tool_execution(tool_name, args, result, duration)
  │     └── logger.agent_communication(Researcher→Manager, "result")
  ├── logger.agent_task_complete(Researcher, task_id, status, duration)
  ├── logger.agent_communication(Manager→Writer, "delegation")
  ├── [Writer.execute_task()]
  │     └── ...
  └── logger.agent_task_complete(Writer, task_id, status, duration)
  |
  v
[RAG检索] ──── logger.rag_retrieval(query, results_count, duration)
  |
  v
[插件加载] ──── logger.plugin_loaded(name, path) / logger.plugin_error(name, error)
  |
  v
输出: Console (可读) + logs/trace_YYYYMMDD.jsonl (机器可读)
```

---

## 三、核心代码原理解析

### 3.1 生产级日志系统 (`utils/logger.py`)

#### 设计理念

日志系统是生产级框架的"黑匣子"，需要满足：
- **全链路追踪**：从请求进入到响应输出，每一步都有记录
- **结构化输出**：JSONL 格式便于 ELK/Splunk 采集分析
- **语义化方法**：每种日志类型有专属方法，避免手动拼接

#### 核心类：TraceLogger

```python
class TraceLogger:
    # 单例模式，全局唯一实例
    _instance = None

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance
```

**双通道输出**：
- `StreamHandler` → 控制台（可读格式，INFO 级别）
- `FileHandler` + `JSONLFormatter` → JSONL 文件（机器可读，DEBUG 级别）

**语义化日志方法**：

| 方法 | 记录内容 | trace_type |
|------|---------|------------|
| `agent_communication()` | Agent 间通信 | `agent_communication` |
| `agent_task_start()` | Agent 开始任务 | `agent_task_start` |
| `agent_task_complete()` | Agent 完成任务 | `agent_task_complete` |
| `llm_call()` | LLM API 调用 | `llm_call` |
| `tool_execution()` | 工具执行 | `tool_execution` |
| `rag_retrieval()` | RAG 检索 | `rag_retrieval` |
| `plugin_loaded()` | 插件加载 | `plugin_loaded` |
| `plugin_error()` | 插件错误 | `plugin_error` |
| `system_event()` | 系统事件 | `system_event` |
| `error()` | 错误 | `error` |

#### JSONLFormatter

将标准 `logging.LogRecord` 转为单行 JSON，自动提取 `extra` 字段：

```python
class JSONLFormatter(logging.Formatter):
    def format(self, record):
        log_entry = {
            "timestamp": ...,
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        # 自动提取 trace_type, agent_name, tool_name 等扩展字段
        for field in extra_fields:
            value = getattr(record, field, None)
            if value is not None:
                log_entry[field] = value
        return json.dumps(log_entry, ensure_ascii=False)
```

#### trace_timer 装饰器

自动记录函数执行耗时，用于性能分析：

```python
@trace_timer(trace_type="tool_execution")
def my_tool(x: int) -> int:
    return x * 2
```

### 3.2 日志集成点

日志已集成到以下核心模块：

| 模块 | 集成位置 | 记录内容 |
|------|---------|---------|
| `core/react.py` | LLM 调用后 | `logger.llm_call(model, tokens, duration)` |
| `core/react.py` | 工具执行后 | `logger.tool_execution(name, args, result, duration)` |
| `memory/rag.py` | 检索完成后 | `logger.rag_retrieval(query, count, duration)` |
| `agents/manager.py` | 任务分发时 | `logger.agent_communication(Manager→Worker)` |
| `agents/manager.py` | 任务完成时 | `logger.agent_task_complete(agent, id, status, duration)` |
| `agents/manager.py` | 结果回传时 | `logger.agent_communication(Worker→Manager)` |
| `plugins/__init__.py` | 插件加载时 | `logger.plugin_loaded()` / `logger.plugin_error()` |
| `main.py` | 启动/退出时 | `logger.system_event()` |
| `ui/app.py` | 请求处理时 | `logger.system_event()` / `logger.error()` |

### 3.3 插件动态加载系统 (`plugins/__init__.py`)

#### 工作原理

```
plugins/
  ├── __init__.py      ← 加载器
  ├── translator.py    ← @tool 装饰器定义的插件
  └── password_gen.py  ← @tool 装饰器定义的插件
```

**加载流程**：
1. `load_plugins()` 扫描 `plugins/` 目录下所有 `.py` 文件
2. 跳过以 `_` 开头的文件（如 `__init__.py`）
3. 使用 `importlib.util` 动态导入模块
4. 模块中使用 `@tool` 装饰器的函数自动注册到 `global_registry`
5. 记录加载日志

**热重载**：CLI 中输入 `/plugins reload` 可重新加载所有插件

### 3.4 Gradio Web UI (`ui/app.py`)

#### 界面布局

```
+--------------------------------------------------+
|  AI Agent Framework                               |
|  Multi-Agent System with RAG, Tool Calling &      |
|  Plugin Support                                   |
+--------------------------------------------------+
|  [Chat Area (4/5)]          | [System Info (1/5)] |
|  - 消息历史                 | - Model             |
|  - 用户输入框               | - API Endpoint      |
|  - 发送按钮                 | - Tools             |
|                             | - Agents            |
|                             | - [Clear Chat]      |
+--------------------------------------------------+
```

#### 多 Agent 执行可视化

当任务被拆解为多步计划时，Web UI 会显示：
- 执行计划（每步的 Agent 和任务描述）
- 各步骤执行状态（OK/FAIL）

### 3.5 Docker 部署

#### Dockerfile 要点

```dockerfile
FROM python:3.11-slim          # 轻量基础镜像
RUN pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple  # 清华源加速
ENV PYTHONUNBUFFERED=1         # 实时输出日志
ENV PYTHONPATH=/app            # 模块搜索路径
EXPOSE 7860                    # Gradio 默认端口
CMD ["python", "main.py", "--web"]  # Web 模式启动
```

#### docker-compose.yml 要点

```yaml
services:
  ai-agent-framework:
    env_file: .env              # API Key 等敏感配置
    volumes:
      - ./data:/app/data        # 知识库 + 对话历史
      - ./logs:/app/logs        # 日志文件
      - ./plugins:/app/plugins  # 插件目录（可热更新）
    ports:
      - "7860:7860"
    restart: unless-stopped     # 自动重启
```

---

## 四、如何运行与测试

### 4.1 环境准备

```bash
# 1. 安装依赖
pip install -r requirements.txt

# 2. 配置 API Key
cp .env.example .env
# 编辑 .env，填入 LLM_API_KEY
```

### 4.2 CLI 模式运行

```bash
python main.py
```

启动后可用命令：

| 命令 | 说明 |
|------|------|
| `/info` | 查看当前配置 |
| `/tools` | 列出可用工具 |
| `/plugins` | 列出插件 |
| `/plugins reload` | 重新加载插件 |
| `/stream` | 切换流式输出 |
| `/speed N` | 设置流式速度（0-100ms/字符） |
| `/rag` | 查看 RAG 状态 |
| `/import PATH` | 导入知识库文档 |
| `/sessions` | 列出历史会话 |
| `/load ID` | 加载历史会话 |
| `/trace` | 查看任务历史 |
| `/board` | 查看消息板 |
| `/clear` | 清空对话 |
| `/quit` | 退出 |

### 4.3 Web UI 模式运行

```bash
python main.py --web
```

浏览器访问 `http://localhost:7860`

### 4.4 Docker 部署

```bash
# 构建并启动
docker-compose up -d --build

# 查看日志
docker-compose logs -f

# 停止
docker-compose down
```

### 4.5 运行测试

```bash
# 运行 Level 5 测试
python -m pytest tests/test_level5.py -v

# 运行全量测试
python -m pytest tests/ -v

# 独立运行测试脚本
python docs/level5/测试脚本/test_level5.py
```

### 4.6 查看日志

```bash
# 查看今天的 Trace 日志
cat logs/trace_$(date +%Y%m%d).jsonl

# 筛选 Agent 通信日志
cat logs/trace_*.jsonl | python -c "
import sys, json
for line in sys.stdin:
    entry = json.loads(line)
    if entry.get('trace_type') == 'agent_communication':
        print(f\"{entry['agent_name']} -> {entry['target_agent']}: {entry['message']}\")
"

# 筛选 LLM 调用日志
cat logs/trace_*.jsonl | python -c "
import sys, json
for line in sys.stdin:
    entry = json.loads(line)
    if entry.get('trace_type') == 'llm_call':
        print(f\"Model: {entry.get('llm_model')}, Tokens: {entry.get('total_tokens')}, Duration: {entry.get('duration_ms', 0):.0f}ms\")
"
```

---

## 五、插件开发指南

### 5.1 创建新插件

只需 3 步：

**Step 1**：在 `plugins/` 目录下创建 `.py` 文件

```python
# plugins/my_plugin.py
from tools.registry import tool

@tool(description="你的工具描述")
def my_tool(param1: str, param2: int = 10) -> str:
    """
    工具函数的详细说明。
    """
    # 实现你的逻辑
    return f"Result: {param1} - {param2}"
```

**Step 2**：重启程序，或在 CLI 中输入 `/plugins reload`

**Step 3**：工具自动注册，Agent 即可调用

### 5.2 插件开发规范

1. **必须使用 `@tool` 装饰器**：这是插件被识别的唯一标识
2. **参数类型注解**：支持 `str`, `int`, `float`, `bool`，自动生成 JSON Schema
3. **返回值必须是 `str`**：所有工具返回值都会被转为字符串
4. **文件名不以 `_` 开头**：以 `_` 开头的文件会被跳过
5. **异常处理**：工具内部异常会被 `ToolDefinition.execute()` 捕获，不会导致崩溃
6. **不要在插件中导入项目其他模块**（除 `tools.registry`），保持插件独立性

### 5.3 插件示例

```python
# plugins/word_counter.py
from tools.registry import tool

@tool(description="统计文本中的单词数量")
def word_counter(text: str) -> str:
    """统计文本中的单词数量"""
    words = text.split()
    return f"单词数量: {len(words)}"
```

---

## 六、日志分析指南

### 6.1 JSONL 日志字段说明

| 字段 | 类型 | 说明 |
|------|------|------|
| `timestamp` | ISO8601 | 事件时间戳 |
| `level` | string | 日志级别 (INFO/ERROR/DEBUG) |
| `logger` | string | Logger 名称 |
| `message` | string | 可读消息 |
| `trace_type` | string | Trace 类型标识 |
| `agent_name` | string | Agent 名称 |
| `target_agent` | string | 目标 Agent |
| `tool_name` | string | 工具名称 |
| `tool_args` | JSON string | 工具参数 |
| `tool_result` | string | 工具结果（截断） |
| `llm_model` | string | LLM 模型名 |
| `prompt_tokens` | int | 输入 Token 数 |
| `completion_tokens` | int | 输出 Token 数 |
| `total_tokens` | int | 总 Token 数 |
| `duration_ms` | float | 耗时（毫秒） |
| `query` | string | RAG 查询文本 |
| `results_count` | int | RAG 检索结果数 |
| `plugin_name` | string | 插件名称 |
| `plugin_path` | string | 插件路径 |
| `task_id` | string | 任务 ID |
| `task_status` | string | 任务状态 |
| `error_message` | string | 错误信息 |

### 6.2 日志文件管理

- 日志文件按日期自动分割：`logs/trace_20260601.jsonl`
- 建议定期归档旧日志（可配合 logrotate）
- Docker 部署时日志挂载到宿主机 `./logs/` 目录

---

## 七、Docker 启动命令速查

```bash
# 构建镜像
docker build -t ai-agent-framework .

# 使用 docker-compose 启动
docker-compose up -d

# 查看运行状态
docker-compose ps

# 查看实时日志
docker-compose logs -f

# 进入容器调试
docker-compose exec ai-agent-framework bash

# 重启服务
docker-compose restart

# 停止并删除容器
docker-compose down

# 完全重建
docker-compose up -d --build --force-recreate
```

---

## 八、Level 5 与前序 Level 的关系

```
Level 1: 单 Agent 对话 ──── 基础骨架
  |
Level 2: Tool Calling ───── 加入工具能力
  |
Level 3: Memory + RAG ───── 加入记忆和知识
  |
Level 4: Multi-Agent ────── 加入多智能体协作
  |
Level 5: 生产级框架 ─────── 加入 UI / 日志 / 插件 / Docker
                                ↑
                          全链路可观测
                          插件化可扩展
                          容器化可部署
```

Level 5 不是推翻重建，而是在 Level 4 的基础上增加"生产级"特性：
- **可观测性**：通过 TraceLogger 实现全链路追踪
- **可扩展性**：通过插件系统实现零代码扩展
- **可用性**：通过 Web UI 降低使用门槛
- **可部署性**：通过 Docker 实现一键部署
