"""
前端应用封装（基于 Gradio）：FrontendApp 类。
从 ui/app.py 迁移核心逻辑，提供主题与样式管理。
"""

try:
    import gradio as gr
    HAS_GRADIO = True
except ImportError:
    HAS_GRADIO = False

from core.config import Config
from agents.manager import AgentManager
from tools.registry import global_registry
from utils.logger import get_trace_logger


# ── 主题与样式管理 ──

def get_cozy_css() -> str:
    """获取温馨治愈系 CSS 样式"""
    # 从 ui/app.py 迁移的核心样式
    return """
@import url('https://fonts.googleapis.com/css2?family=Nunito:wght@400;500;600;700;800&family=Quicksand:wght@400;500;600;700&display=swap');

:root {
    --bg-main: #FDFBF7;
    --card-bg: rgba(255, 255, 255, 0.72);
    --card-border: rgba(180, 165, 145, 0.12);
    --card-shadow: 0 2px 16px rgba(139, 115, 85, 0.06);
    --sage: #A8B5A0;
    --sage-light: #C8D4C2;
    --sage-deep: #8A9B82;
    --dusty-pink: #D4A9A9;
    --dusty-pink-light: #E8CECE;
    --dusty-pink-deep: #BF8E8E;
    --warm-wood: #C4A882;
    --warm-wood-light: #DDD0BE;
    --warm-wood-deep: #A8906E;
    --soft-lavender: #B8B0CC;
    --soft-lavender-light: #D5D0E2;
    --text-primary: #4A3F35;
    --text-secondary: #7A6F63;
    --text-tertiary: #A89E93;
    --text-on-accent: #FFFFFF;
    --radius-sm: 10px;
    --radius-md: 16px;
    --radius-lg: 20px;
    --radius-pill: 999px;
    --font-display: 'Quicksand', 'Nunito', sans-serif;
    --font-body: 'Nunito', 'Quicksand', -apple-system, sans-serif;
    --line-height: 1.6;
}

@media (prefers-color-scheme: dark) {
    :root {
        --bg-main: #2C2824;
        --card-bg: rgba(58, 52, 46, 0.75);
        --card-border: rgba(140, 125, 105, 0.18);
        --card-shadow: 0 2px 16px rgba(0, 0, 0, 0.18);
        --sage: #8A9B82; --sage-light: #5A6B52;
        --dusty-pink: #BF8E8E; --dusty-pink-light: #6B4A4A;
        --warm-wood: #A8906E; --warm-wood-light: #6B5A44;
        --soft-lavender: #9A90B0; --soft-lavender-light: #5A5268;
        --text-primary: #E8E0D6; --text-secondary: #B8AEA2; --text-tertiary: #8A8078;
    }
}

html, body {
    height: 100% !important;
    overflow: hidden !important;
    margin: 0 !important;
    padding: 0 !important;
}

body, gradio-app, .gradio-container, .wrap.center.full {
    background-color: var(--bg-main) !important;
}

gradio-app { height: 100vh !important; overflow: hidden !important; }
.gradio-container {
    max-width: 1200px !important; height: 100vh !important;
    margin: 0 auto !important; padding: 12px 20px 10px !important;
    background: transparent !important;
    display: flex !important; flex-direction: column !important; overflow: hidden !important;
}
.gradio-container > .main {
    flex: 1 !important; display: flex !important;
    flex-direction: column !important; overflow: hidden !important;
    min-height: 0 !important; gap: 0 !important;
}

.cozy-header { display: flex; align-items: center; justify-content: center; gap: 14px; padding: 6px 0 4px; flex-shrink: 0; }
.cozy-header h1 {
    font-family: var(--font-display) !important; font-weight: 800 !important; font-size: 1.4em !important;
    background: linear-gradient(135deg, var(--dusty-pink), var(--warm-wood), var(--sage));
    -webkit-background-clip: text; -webkit-text-fill-color: transparent; background-clip: text;
    margin: 0 !important; letter-spacing: -0.3px;
}
.cozy-header p { font-family: var(--font-display) !important; color: var(--text-tertiary) !important; font-size: 0.82em !important; font-weight: 500 !important; margin: 0 !important; }

.top-bar { display: flex; align-items: center; justify-content: space-between; padding: 0 0 6px; flex-shrink: 0; }
.cozy-divider { height: 1px; background: linear-gradient(90deg, transparent 2%, var(--dusty-pink-light), var(--warm-wood-light), var(--sage-light), var(--soft-lavender-light), transparent 98%); border: none; margin: 0 0 8px; flex-shrink: 0; }
.main-row { flex: 1 !important; min-height: 0 !important; overflow: hidden !important; }

.chat-area { border-radius: var(--radius-lg) !important; overflow: hidden; border: 1px solid var(--card-border) !important; background: var(--card-bg) !important; backdrop-filter: blur(12px) !important; box-shadow: var(--card-shadow) !important; }
.chatbot .message { border-radius: var(--radius-md) !important; padding: 12px 18px !important; font-size: 0.92em !important; line-height: var(--line-height) !important; max-width: 82% !important; }
.chatbot .message.user { background: linear-gradient(135deg, var(--dusty-pink-light), var(--warm-wood-light)) !important; border: none !important; color: var(--text-primary) !important; }
.chatbot .message.assistant { background: rgba(168, 181, 160, 0.12) !important; border: 1px solid rgba(168, 181, 160, 0.10) !important; color: var(--text-primary) !important; }

.input-row { display: flex; gap: 8px; align-items: center; padding-top: 8px; flex-shrink: 0; }
.input-row textarea, .input-row input { border-radius: var(--radius-pill) !important; border: 1.5px solid var(--card-border) !important; padding: 11px 20px !important; font-size: 0.92em !important; background: #FFFFFF !important; color: var(--text-primary) !important; }
.input-row textarea:focus, .input-row input:focus { border-color: var(--sage) !important; box-shadow: 0 0 0 3px rgba(168, 181, 160, 0.15) !important; outline: none !important; }
.send-btn { border-radius: var(--radius-pill) !important; padding: 10px 22px !important; font-family: var(--font-display) !important; font-weight: 700 !important; font-size: 0.88em !important; background: var(--sage) !important; color: var(--text-on-accent) !important; border: none !important; box-shadow: 0 2px 10px rgba(168, 181, 160, 0.30) !important; }
.send-btn:hover { background: var(--sage-deep) !important; transform: translateY(-1px) scale(1.03); }

.sidebar-card { background: var(--card-bg) !important; backdrop-filter: blur(14px) !important; border-radius: var(--radius-md) !important; padding: 14px !important; box-shadow: var(--card-shadow) !important; border: 1px solid var(--card-border) !important; margin-bottom: 8px !important; }
.sidebar-card h3 { font-family: var(--font-display) !important; font-weight: 700 !important; color: var(--text-primary) !important; font-size: 0.88em !important; margin: 0 0 10px 0 !important; }
.info-item { display: flex; align-items: center; gap: 8px; padding: 4px 0; font-size: 0.8em; color: var(--text-secondary); }
.info-item .icon { font-size: 1em; width: 18px; text-align: center; flex-shrink: 0; }
.info-item .label { font-weight: 600; color: var(--text-primary); min-width: 40px; }
.info-item .value { color: var(--text-secondary); word-break: break-all; font-size: 0.9em; }

.tool-tag { display: inline-block; padding: 3px 9px; border-radius: var(--radius-pill); font-size: 0.7em; font-weight: 600; margin: 2px 2px; cursor: default; }
.tool-tag.builtin { background: rgba(168, 181, 160, 0.18); color: var(--sage-deep); }
.tool-tag.plugin { background: rgba(184, 176, 204, 0.18); color: var(--soft-lavender); }

.clear-btn { border-radius: var(--radius-md) !important; padding: 9px 16px !important; font-family: var(--font-display) !important; font-weight: 600 !important; font-size: 0.82em !important; background: transparent !important; color: var(--text-tertiary) !important; border: 1.5px dashed var(--card-border) !important; width: 100% !important; }
.clear-btn:hover { border-color: var(--dusty-pink) !important; color: var(--dusty-pink-deep) !important; }

.status-dot { display: inline-block; width: 6px; height: 6px; border-radius: 50%; margin-right: 4px; background: var(--sage); animation: breathe 2.5s ease-in-out infinite; }
@keyframes breathe { 0%, 100% { opacity: 1; } 50% { opacity: 0.7; } }
.plan-badge { display: inline-block; padding: 4px 12px; border-radius: var(--radius-pill); background: rgba(196, 168, 130, 0.15); font-size: 0.76em; font-weight: 700; color: var(--warm-wood-deep); margin-bottom: 6px; }

::-webkit-scrollbar { width: 4px; }
::-webkit-scrollbar-track { background: transparent; }
::-webkit-scrollbar-thumb { background: rgba(139, 115, 85, 0.12); border-radius: 2px; }
footer { display: none !important; }

@media (max-width: 768px) {
    .cozy-header h1 { font-size: 1.1em !important; }
    .cozy-header p { display: none; }
}
"""


def get_top_bar_html() -> str:
    """获取顶栏 HTML"""
    return """
<div class="top-bar">
    <div class="cozy-header">
        <h1>Cozy AI Workshop</h1>
        <p>A warm little studio where AI helpers collaborate just for you</p>
    </div>
</div>
"""


def build_sidebar_html() -> str:
    """构建侧边栏 HTML"""
    config = Config()
    tool_names = global_registry.tool_names
    builtin_tools = ["get_current_time", "calculator", "web_search"]
    plugin_tools = [t for t in tool_names if t not in builtin_tools]

    tool_tags_html = ""
    for t in builtin_tools:
        if t in tool_names:
            tool_tags_html += f'<span class="tool-tag builtin">{t}</span>'
    for t in plugin_tools:
        tool_tags_html += f'<span class="tool-tag plugin">{t}</span>'

    return f"""
    <div class="sidebar-card">
        <h3>Status</h3>
        <div class="info-item">
            <span class="icon">&#9881;</span>
            <span class="label">Model</span>
            <span class="value">{config.llm_model}</span>
        </div>
        <div class="info-item">
            <span class="icon">&#9741;</span>
            <span class="label">API</span>
            <span class="value">{config.llm_base_url.replace('https://', '').replace('http://', '')}</span>
        </div>
        <div class="info-item">
            <span class="icon">&#9728;</span>
            <span class="label">Status</span>
            <span class="value"><span class="status-dot"></span>Online</span>
        </div>
    </div>
    <div class="sidebar-card">
        <h3>Tools</h3>
        <div style="line-height: 2.2;">{tool_tags_html}</div>
    </div>
    """


class ThemeManager:
    """
    主题与样式管理器。
    支持切换不同的 UI 主题和自定义样式。
    """

    # 内置主题
    THEMES = {
        "cozy": {
            "name": "温馨治愈系",
            "css": None,  # 使用默认 get_cozy_css()
        },
        "minimal": {
            "name": "极简风",
            "css": """
:root { --bg-main: #FAFAFA; --card-bg: #FFFFFF; --card-border: #E0E0E0; --text-primary: #333333; --text-secondary: #666666; }
.gradio-container { max-width: 900px !important; }
""",
        },
    }

    def __init__(self, theme_name: str = "cozy"):
        self.current_theme = theme_name

    def get_css(self) -> str:
        """获取当前主题的 CSS"""
        theme = self.THEMES.get(self.current_theme, self.THEMES["cozy"])
        if theme["css"] is None:
            return get_cozy_css()
        return theme["css"]

    def set_theme(self, theme_name: str) -> bool:
        """切换主题"""
        if theme_name in self.THEMES:
            self.current_theme = theme_name
            return True
        return False

    def list_themes(self) -> list[dict]:
        """列出所有可用主题"""
        return [
            {"id": k, "name": v["name"]}
            for k, v in self.THEMES.items()
        ]


class FrontendApp:
    """
    前端应用封装（基于 Gradio）。
    从 ui/app.py 迁移核心逻辑，提供主题与样式管理。
    """

    def __init__(self, agent_manager=None, theme: str = "cozy"):
        if not HAS_GRADIO:
            raise ImportError("Gradio 未安装，请运行: pip install gradio")

        self.agent_manager = agent_manager
        self.theme_manager = ThemeManager(theme)
        self.logger = get_trace_logger()
        self._manager_instance = agent_manager

    def _ensure_manager(self):
        """确保 AgentManager 已初始化"""
        if self._manager_instance is not None:
            return self._manager_instance

        config = Config()
        if not config.is_configured:
            return None

        from memory.conversation_store import ConversationStore
        from memory.rag import RAGModule
        from pathlib import Path

        conversation_store = ConversationStore()
        rag_module = None
        try:
            rag_module = RAGModule()
            knowledge_path = Path(__file__).resolve().parent.parent.parent / "data" / "knowledge"
            if knowledge_path.exists() and rag_module.document_count == 0:
                rag_module.add_directory(str(knowledge_path))
        except Exception:
            pass

        self._manager_instance = AgentManager(
            tool_registry=global_registry,
            rag_module=rag_module,
            conversation_store=conversation_store,
        )
        return self._manager_instance

    def _chat_respond(self, message, chat_history):
        """处理聊天消息"""
        manager = self._ensure_manager()
        if manager is None:
            chat_history.append({"role": "user", "content": message})
            chat_history.append({"role": "assistant", "content": "API Key not configured. Please set LLM_API_KEY in .env file."})
            return "", chat_history

        self.logger.system_event(f"Web UI received message: {message[:50]}...")
        chat_history.append({"role": "user", "content": message})

        try:
            result = manager.run(message)
            response = result["response"]

            if result["decomposed"]:
                plan_lines = ['<span class="plan-badge">Multi-Agent Plan</span>\n']
                for step in result["plan"]:
                    agent_name = step.get("agent", "?")
                    initial = agent_name[0] if agent_name else "?"
                    plan_lines.append(
                        f"- [{initial}] Step {step.get('step', '?')}: **{agent_name}** -> {step.get('task', '?')}"
                    )
                plan_lines.append("")
                for task in result["tasks"]:
                    mark = "+" if task["status"] == "completed" else "x"
                    plan_lines.append(
                        f"  [{mark}] {task['agent']}: {task['description'][:60]}..."
                    )
                plan_lines.append("\n---\n")
                response = "\n".join(plan_lines) + response

            chat_history.append({"role": "assistant", "content": response})
        except Exception as e:
            self.logger.error(f"Web UI chat error: {e}")
            chat_history.append({"role": "assistant", "content": f"Something went wrong: {e}"})

        return "", chat_history

    def build_ui(self) -> "gr.Blocks":
        """构建 Gradio UI"""
        css = self.theme_manager.get_css()
        top_bar = get_top_bar_html()
        sidebar = build_sidebar_html()

        with gr.Blocks(title="Cozy AI Workshop", fill_height=True) as demo:
            gr.HTML(top_bar)
            gr.HTML('<hr class="cozy-divider">')

            with gr.Row(elem_classes=["main-row"]):
                with gr.Column(scale=7, min_width=400):
                    chatbot = gr.Chatbot(
                        label="",
                        elem_classes=["chat-area"],
                        placeholder="<div style='text-align:center;padding:40px 20px;color:#A89E93;font-size:1em;'>Say hi to start a conversation</div>",
                    )
                    with gr.Row(elem_classes=["input-row"]):
                        msg_input = gr.Textbox(
                            placeholder="Type something nice here...",
                            show_label=False,
                            scale=9,
                            elem_classes=["input-row"],
                        )
                        send_btn = gr.Button(
                            "Send",
                            variant="primary",
                            scale=1,
                            elem_classes=["send-btn"],
                        )

                with gr.Column(scale=3, min_width=200):
                    gr.HTML(sidebar)
                    clear_btn = gr.Button(
                        "Clear Chat",
                        variant="secondary",
                        elem_classes=["clear-btn"],
                    )

            msg_input.submit(
                self._chat_respond,
                [msg_input, chatbot],
                [msg_input, chatbot],
            )
            send_btn.click(
                self._chat_respond,
                [msg_input, chatbot],
                [msg_input, chatbot],
            )
            clear_btn.click(
                lambda: ([], ""),
                None,
                [chatbot, msg_input],
            )

        return demo

    def launch(self, server_name: str = "0.0.0.0", server_port: int = 7860, share: bool = False, **kwargs):
        """启动前端应用"""
        demo = self.build_ui()
        css = self.theme_manager.get_css()
        demo.launch(
            server_name=server_name,
            server_port=server_port,
            share=share,
            css=css,
            **kwargs,
        )


def create_app(agent_manager=None, theme: str = "cozy") -> "gr.Blocks":
    """
    便捷函数：创建 Gradio Blocks 应用。
    """
    app = FrontendApp(agent_manager=agent_manager, theme=theme)
    return app.build_ui()


def main():
    """启动 Web UI（默认入口）"""
    logger = get_trace_logger()

    # 加载插件
    try:
        from plugins import load_plugins
        logger.system_event("Loading plugins...")
        loaded = load_plugins()
        logger.system_event(f"Plugins loaded: {loaded}")
    except ImportError:
        logger.system_event("plugins module not found, skipping plugin loading")

    # 启动前端
    logger.system_event("Starting Web UI...")
    app = FrontendApp()
    app.launch()


if __name__ == "__main__":
    main()
