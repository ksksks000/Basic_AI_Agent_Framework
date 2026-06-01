# Level 3 操作手册 — Memory + RAG Agent

## 一、本阶段新增功能

| 功能 | 文件 | 说明 |
|------|------|------|
| 对话持久化 | `memory/conversation_store.py` | JSON 文件存储，支持多会话管理 |
| 文本切片 | `memory/rag.py` (TextChunker) | 按固定大小+重叠切分，保持语义完整 |
| 文档加载 | `memory/rag.py` (DocumentLoader) | 支持 .txt / .md 文件和目录递归加载 |
| RAG 检索 | `memory/rag.py` (RAGModule) | 基于 chromadb 向量存储与相似度检索 |
| RAG 上下文注入 | `core/agent.py` | 对话前自动检索知识库，注入相关文档片段 |
| 对话截断 | `core/agent.py` | 滑动窗口策略，保留最近 20 条消息 |
| CLI 增强 | `main.py` | 新增 /sessions /load /rag /import 命令 |
| 示例知识库 | `data/knowledge/` | 3 篇示例文档（AI/Python/ReAct+RAG） |

---

## 二、核心代码原理解析

### 2.1 RAG 流水线

RAG（Retrieval-Augmented Generation）的核心流程：

```
用户提问 "什么是 ReAct？"
    │
    ▼
┌─ 1. 检索（Retrieval）──────────────────────────┐
│  将问题向量化，在 chromadb 中做相似度搜索        │
│  返回 Top-K 最相关的文档片段                     │
└────────────────────┬───────────────────────────┘
                     │
                     ▼
┌─ 2. 增强（Augmentation）───────────────────────┐
│  将检索到的文档片段格式化后注入 System Prompt     │
│  [System] 你是助手...                           │
│  [System] === 知识库检索结果 ===                 │
│           [文档1 - 来源: react_rag.txt]          │
│           ReAct 是一种将推理和行动结合的范式...   │
│           === 知识库检索结果结束 ===              │
└────────────────────┬───────────────────────────┘
                     │
                     ▼
┌─ 3. 生成（Generation）─────────────────────────┐
│  LLM 基于增强后的 Prompt 生成回答                │
│  → "ReAct 是一种将推理和行动结合的 AI Agent 范式" │
└─────────────────────────────────────────────────┘
```

### 2.2 TextChunker — 文本切片策略

```python
chunker = TextChunker(chunk_size=500, chunk_overlap=100, separator="\n\n")
```

- **chunk_size**：每个文本块的最大字符数
- **chunk_overlap**：相邻块的重叠字符数，保证跨块语义不丢失
- **separator**：优先按分隔符切分，保持段落完整性

### 2.3 ConversationStore — 会话持久化

```python
# 保存对话
session_id = store.save(conversation)

# 加载对话
conversation = store.load(session_id)

# 列出所有会话
sessions = store.list_sessions()
```

存储格式：每个会话一个 JSON 文件，包含 `session_id`、`created_at`、`messages` 等字段。

### 2.4 Agent 对话截断策略

```python
MAX_CONTEXT_MESSAGES = 20

def _trim_messages(self, messages):
    system_msgs = [m for m in messages if m["role"] == "system"]
    non_system_msgs = [m for m in messages if m["role"] != "system"]
    keep_count = MAX_CONTEXT_MESSAGES - len(system_msgs)
    trimmed = non_system_msgs[-keep_count:]
    return system_msgs + trimmed
```

- 始终保留系统消息（包括 RAG 上下文注入的 system 消息）
- 非系统消息只保留最近 N 条
- 解决 Level 1 遗留的对话历史无限增长问题

---

## 三、如何运行与测试

### 3.1 安装依赖

```bash
pip install -r requirements.txt
# 或单独安装 chromadb
pip install chromadb -i https://pypi.tuna.tsinghua.edu.cn/simple
```

### 3.2 运行 CLI

```bash
python main.py
```

首次运行会自动加载 `data/knowledge/` 目录下的文档到知识库。

### 3.3 测试 RAG 检索

在 CLI 中输入以下问题来测试知识库检索：

| 测试问题 | 预期行为 |
|----------|----------|
| "什么是 ReAct 范式？" | 从知识库检索 react_rag.txt 相关内容 |
| "Python 有什么特点？" | 从知识库检索 python.txt 相关内容 |
| "AI 的发展历程是什么？" | 从知识库检索 ai_intro.txt 相关内容 |

### 3.4 CLI 新增命令

| 命令 | 功能 |
|------|------|
| `/rag` | 查看 RAG 知识库状态 |
| `/import <路径>` | 导入文档到知识库 |
| `/sessions` | 列出已保存的会话 |
| `/load <session_id>` | 加载历史会话 |

### 3.5 如何导入知识库文档

**方式一：放入 data/knowledge/ 目录**

将 .txt 或 .md 文件放入 `data/knowledge/` 目录，重启程序时自动加载。

**方式二：使用 /import 命令**

```
/import data/knowledge/new_doc.txt
/import data/knowledge/
```

**方式三：代码调用**

```python
from memory.rag import RAGModule

rag = RAGModule()
rag.add_directory("path/to/your/docs")
rag.add_document("path/to/single/file.txt")
rag.add_text("直接添加的文本内容", metadata={"source": "manual"})
```

### 3.6 运行测试

```bash
python -m pytest tests/test_level3.py -v
python -m pytest tests/ -v    # 运行全部测试
```

---

## 四、Level 3 架构图

```
┌──────────────────────────────────────────────────────────┐
│                       main.py                            │
│                   ┌─────────────┐                        │
│                   │  Agent.run  │                        │
│                   └──────┬──────┘                        │
│                          │                               │
│          ┌───────────────▼───────────────┐               │
│          │  _build_messages_with_rag()   │               │
│          │  1. trim_messages()           │               │
│          │  2. RAG retrieve context      │──── RAGModule │
│          │  3. inject into messages      │     ┌───────┐ │
│          └───────────────┬───────────────┘     │chroma │ │
│                          │                     │  db   │ │
│          ┌───────────────▼───────────────┐     └───────┘ │
│          │       ReActEngine            │               │
│          │  Thought → Action → Obs      │               │
│          └───────────────┬───────────────┘               │
│                          │                               │
│          ┌───────────────▼───────────────┐               │
│          │    ConversationStore          │               │
│          │    save() → JSON file         │               │
│          │    load() ← JSON file         │               │
│          └───────────────────────────────┘               │
└──────────────────────────────────────────────────────────┘
```

---

## 五、Embedding 函数说明

当前使用 `SimpleHashEmbeddingFunction`（基于 hash 的简易 Embedding），**无需下载模型**，适合开发测试。

生产环境建议替换为：
- **sentence-transformers**：本地运行，质量高
- **OpenAI Embedding**：API 调用，质量最高

替换方式：修改 `memory/rag.py` 中 `SimpleHashEmbeddingFunction` 为其他实现即可。
