# Level 1 操作手册 — 单 Agent 对话系统

## 一、本阶段新增功能

| 功能 | 文件 | 说明 |
|------|------|------|
| 配置管理 | `core/config.py` | 单例模式，从 `.env` 加载 API Key / 模型参数 |
| LLM 调用封装 | `core/llm_client.py` | 兼容 OpenAI / DeepSeek，支持流式 / 非流式 / token 统计 |
| 对话管理 | `core/conversation.py` | 消息列表管理，系统提示词，多轮上下文 |
| CLI 交互 | `main.py` | 命令行 REPL，支持 `/clear` `/info` `/quit` |
| 单元测试 | `tests/test_level1.py` | 16 项测试覆盖 Config / Conversation / LLMClient |

---

## 二、核心代码原理解析

### 2.1 Config — 单例配置管理

```python
class Config:
    _instance = None       # 类变量持有唯一实例
    _loaded = False        # 防止重复加载

    def __new__(cls):      # __new__ 控制实例创建
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance
```

**设计要点**：
- **单例模式**：确保全局只有一个 Config 实例，避免重复读取 `.env`
- **优先级链**：环境变量 > `.env` 文件 > 默认值
- **脱敏输出**：`repr()` 中 API Key 只显示前 8 位 + `...`

### 2.2 LLMClient — 多后端兼容

```python
self.client = OpenAI(
    api_key=self.config.llm_api_key,
    base_url=self.config.llm_base_url,   # 切换此值即可换后端
)
```

**设计要点**：
- 基于 OpenAI SDK，DeepSeek 等兼容 API 只需改 `base_url`
- 三种调用模式：
  - `chat()` — 普通调用，返回完整文本
  - `_chat_stream()` — 流式输出，Python 生成器逐步返回
  - `chat_with_usage()` — 带 token 统计的调用
- 流式输出使用 Python **生成器**，调用方可逐步获取内容

### 2.3 Conversation — 消息列表管理

```python
def get_messages(self) -> list[dict]:
    return list(self.messages)   # 返回副本，防止外部篡改
```

**设计要点**：
- `get_messages()` 返回**浅拷贝**，保护内部数据不被外部修改
- `clear(keep_system=True)` 清空对话但保留系统提示词
- `turn_count` 只计算 user 消息数，`message_count` 计算全部消息
- `get_last_response()` 逆序查找最后一条 assistant 消息

---

## 三、如何运行与测试

### 3.1 环境准备

```bash
# 1. 安装依赖
pip install -r requirements.txt

# 2. 配置 API Key
copy .env.example .env
# 编辑 .env，填入你的 DeepSeek 或 OpenAI API Key
```

### 3.2 运行 CLI 对话

```bash
python main.py
```

### 3.3 运行测试

```bash
# pytest 方式
python -m pytest tests/test_level1.py -v

# 独立运行方式
python docs/level1/测试脚本/test_level1.py
```

### 3.4 CLI 命令

| 命令 | 功能 |
|------|------|
| 直接输入文字 | 与 AI 对话 |
| `/clear` | 清空对话历史（保留系统提示词） |
| `/info` | 查看当前配置和对话状态 |
| `/quit` | 退出程序 |

---

## 四、Level 1 架构说明

```
┌──────────── main.py ────────────┐
│                                 │
│  User Input                     │
│      │                          │
│      ▼                          │
│  ┌──────────────┐               │
│  │ Conversation │ ◄── 管理消息  │
│  └──────┬───────┘               │
│         │ get_messages()        │
│         ▼                       │
│  ┌──────────────┐               │
│  │  LLMClient   │ ◄── 调用 API │
│  └──────┬───────┘               │
│         │ response              │
│         ▼                       │
│  ┌──────────────┐               │
│  │   Config     │ ◄── 读取配置  │
│  └──────────────┘               │
│                                 │
└─────────────────────────────────┘
```

**数据流**：

```
User → Conversation.add_user_msg()
     → LLMClient.chat(Conversation.get_messages())
     → Conversation.add_assistant_msg(response)
     → Print response to CLI
```

---

## 五、项目目录结构

```
ai_agent_framework/
├── core/                    # 核心模块
│   ├── __init__.py
│   ├── config.py            # 配置管理
│   ├── llm_client.py        # LLM API 调用封装
│   └── conversation.py      # 对话历史管理
├── tools/                   # 工具模块 (L2+)
├── memory/                  # 记忆模块 (L3+)
├── agents/                  # 多智能体模块 (L4+)
├── ui/                      # 用户界面 (L5)
├── utils/                   # 工具函数 (L5)
├── plugins/                 # 插件目录 (L5)
├── tests/                   # 测试目录
│   └── test_level1.py
├── docs/                    # 文档目录
│   └── level1/              # Level 1 交付物
│       ├── 测试脚本/
│       ├── 操作手册/
│       └── 检测报告/
├── data/                    # 数据目录
├── main.py                  # 入口文件
├── requirements.txt         # 依赖清单
├── .env.example             # 环境变量示例
└── .gitignore               # Git 忽略规则
```
