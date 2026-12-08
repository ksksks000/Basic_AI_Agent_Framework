import sys
import json
import time
import argparse
from pathlib import Path
from core.config import Config
from core.scheduler import Scheduler
from core.event_bus import EventBus
from core.lifecycle import LifecycleManager, LifecycleState
from agents.manager import AgentManager
from agents.planner import Planner
from agents.memory import AgentMemory
from agents.tools import AgentToolManager
from tools.registry import global_registry
import tools.builtins
from plugins import load_plugins, list_plugins
from memory.conversation_store import ConversationStore
from memory.rag import RAGModule
from memory.short_term import ShortTermMemory
from memory.long_term import LongTermMemory
from memory.vector_store import VectorStore
from memory.summarizer import Summarizer
from pipeline import Pipeline
from protocols import MCPServer, MCPClient
from observability import Tracer, MetricsCollector, Visualizer
from skills import SkillManager, load_builtin_skills, load_external_skills
from config import load_config
from utils.logger import get_trace_logger

BANNER = r"""
+==================================================+
|       AI Agent Framework - Level 5               |
|       Production-Grade Framework v5.0             |
+==================================================+
|  Features:                                       |
|    - Multi-Agent (Manager/Researcher/Writer)      |
|    - RAG Knowledge Base                           |
|    - Plugin / Skill System                        |
|    - Production Logging & Observability            |
|    - Stream Output with Speed Control             |
|    - Docker Deployment                            |
|    - Event Bus / Scheduler / Lifecycle            |
|    - Pipeline / Protocols (MCP, WebSocket)        |
|                                                  |
|  Commands:                                       |
|    /clear /info /tools /trace /board              |
|    /rag /import PATH /sessions /load ID           |
|    /plugins       List & reload plugins           |
|    /skills        List available skills           |
|    /metrics       Show system metrics             |
|    /stream        Toggle stream output            |
|    /speed N       Set stream speed (0-100ms)      |
|    /quit          Exit program                    |
+==================================================+
"""

KNOWLEDGE_DIR = str(Path(__file__).resolve().parent / "data" / "knowledge")
STREAM_ENABLED = True
STREAM_DELAY = 0.02


def create_manager() -> AgentManager:
    logger = get_trace_logger()
    config = Config()
    if not config.is_configured:
        print("[ERROR] LLM API Key not configured!")
        sys.exit(1)

    conversation_store = ConversationStore()
    rag_module = None
    try:
        rag_module = RAGModule()
        knowledge_path = Path(KNOWLEDGE_DIR)
        if knowledge_path.exists() and rag_module.document_count == 0:
            logger.system_event("Loading knowledge base...")
            chunk_count = rag_module.add_directory(str(knowledge_path))
            logger.system_event(f"Knowledge base indexed: {chunk_count} chunks")
    except ImportError:
        logger.system_event("chromadb not installed, RAG disabled")
    except Exception as e:
        logger.system_event(f"RAG init failed: {e}")

    manager = AgentManager(
        tool_registry=global_registry,
        rag_module=rag_module,
        conversation_store=conversation_store,
    )
    return manager


def handle_command(cmd: str, manager: AgentManager, state: dict) -> bool:
    parts = cmd.strip().split(maxsplit=1)
    command = parts[0].lower()
    arg = parts[1] if len(parts) > 1 else ""
    logger = get_trace_logger()

    if command == "/quit":
        logger.system_event("User quit")
        print("Goodbye!")
        return False
    elif command == "/clear":
        manager.clear_conversation()
        logger.system_event("Conversation cleared")
        print("Conversation history cleared")
    elif command == "/info":
        config = Config()
        print(f"Config: {config}")
        print(f"Manager: {manager}")
        print(f"Stream: {'ON' if state['stream'] else 'OFF'}, Speed: {state['delay']*1000:.0f}ms/char")
    elif command == "/tools":
        print(f"Available tools ({global_registry.tool_count}):")
        print(global_registry.get_tools_description())
    elif command == "/trace":
        if manager._task_history:
            print(f"Task history ({len(manager._task_history)} tasks):")
            for t in manager._task_history[-5:]:
                print(f"  [{t['status']}] {t['agent']}: {t['description'][:60]}...")
        else:
            print("No task history yet.")
    elif command == "/board":
        messages = manager.message_board.get_latest(10)
        if messages:
            print(f"Message Board ({manager.message_board.message_count} messages):")
            for m in messages:
                print(f"  [{m['sender']}] ({m['type']}): {m['content'][:80]}")
        else:
            print("Message board is empty.")
    elif command == "/plugins":
        plugins = list_plugins()
        if plugins:
            print(f"Available plugins ({len(plugins)}):")
            for p in plugins:
                print(f"  {p['filename']}")
        else:
            print("No plugins found in plugins/ directory.")
        if arg.lower() == "reload":
            loaded = load_plugins()
            print(f"Reloaded plugins: {loaded}")
            print(f"Tools now: {global_registry.tool_names}")
    elif command == "/skills":
        skill_mgr = SkillManager()
        builtin = load_builtin_skills()
        external = load_external_skills()
        all_skills = skill_mgr.list_skills()
        if all_skills:
            print(f"Available skills ({len(all_skills)}):")
            for s in all_skills:
                src = "builtin" if s in [sk["name"] for sk in builtin] else "external"
                print(f"  [{src}] {s}")
        else:
            print("No skills registered.")
    elif command == "/metrics":
        collector = MetricsCollector()
        report = collector.export()
        if report:
            print("System Metrics:")
            for name, data in report.items():
                print(f"  {name}: {data}")
        else:
            print("No metrics collected yet.")
    elif command == "/sessions":
        if not manager.conversation_store:
            print("Conversation store not available")
        else:
            sessions = manager.conversation_store.list_sessions()
            if not sessions:
                print("No saved sessions")
            else:
                for s in sessions:
                    print(f"  {s['session_id']} | {s['created_at'][:19]} | {s['turn_count']} turns")
    elif command == "/load":
        if not arg:
            print("Usage: /load <session_id>")
        elif manager.load_session(arg):
            print(f"Session loaded: {arg}")
        else:
            print(f"Failed to load session: {arg}")
    elif command == "/rag":
        if manager.rag_module:
            print(f"RAG: {manager.rag_module}")
        else:
            print("RAG not available")
    elif command == "/import":
        if not arg:
            print("Usage: /import <path>")
        elif not manager.rag_module:
            print("RAG not available")
        else:
            path = Path(arg)
            if not path.exists():
                print(f"Path not found: {arg}")
            elif path.is_file():
                count = manager.rag_module.add_document(str(path))
                print(f"Indexed {count} chunks from {path.name}")
            elif path.is_dir():
                count = manager.rag_module.add_directory(str(path))
                print(f"Indexed {count} chunks from directory")
    elif command == "/stream":
        state["stream"] = not state["stream"]
        print(f"Stream output: {'ON' if state['stream'] else 'OFF'}")
    elif command == "/speed":
        try:
            ms = int(arg)
            ms = max(0, min(100, ms))
            state["delay"] = ms / 1000.0
            print(f"Stream speed set to {ms}ms/char")
        except (ValueError, IndexError):
            print(f"Usage: /speed <0-100>  (current: {state['delay']*1000:.0f}ms)")
    else:
        print("Unknown command. Type /quit to exit.")
    return True


def print_streaming(text: str, delay: float = 0.02) -> None:
    for char in text:
        print(char, end="", flush=True)
        if delay > 0:
            time.sleep(delay)
    print()


def chat_loop(manager: AgentManager) -> None:
    logger = get_trace_logger()
    state = {"stream": STREAM_ENABLED, "delay": STREAM_DELAY}

    while True:
        try:
            user_input = input("\nYou: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye!")
            break

        if not user_input:
            continue
        if user_input.startswith("/"):
            if not handle_command(user_input, manager, state):
                break
            continue

        try:
            print("Manager: ", end="", flush=True)
            result = manager.run(user_input)

            if result["decomposed"]:
                print(f"[Plan: {len(result['plan'])} steps]")
                for step in result["plan"]:
                    print(f"  Step {step.get('step', '?')}: {step.get('agent', '?')} -> {step.get('task', '?')[:50]}...")
                print()
                for task in result["tasks"]:
                    icon = "OK" if task["status"] == "completed" else "FAIL"
                    print(f"  [{icon}] {task['agent']}: {task['description'][:50]}...")
                print()

            response = result["response"]
            if state["stream"]:
                print_streaming(response, delay=state["delay"])
            else:
                print(response)

        except Exception as e:
            logger.error(f"Request failed: {e}")
            print(f"\n[ERROR] Request failed: {e}")


def main():
    parser = argparse.ArgumentParser(description="AI Agent Framework")
    parser.add_argument("--web", action="store_true", help="Launch Web UI (Gradio)")
    args = parser.parse_args()

    logger = get_trace_logger()
    logger.system_event("AI Agent Framework starting...")

    print(BANNER)

    logger.system_event("Loading plugins...")
    loaded = load_plugins()
    logger.system_event(f"Plugins loaded: {loaded}")

    if args.web:
        logger.system_event("Launching Web UI mode")
        from ui.app import main as web_main
        web_main()
        return

    manager = create_manager()
    print(f"[OK] Model: {manager.llm_client.config.llm_model}")
    print(f"[OK] Workers: {list(manager.workers.keys())}")
    print(f"[OK] Tools: {global_registry.tool_names}")
    if manager.rag_module:
        print(f"[OK] RAG: {manager.rag_module.document_count} chunks")
    if loaded:
        print(f"[OK] Plugins: {loaded}")
    print(f"[OK] Stream: {'ON' if STREAM_ENABLED else 'OFF'} ({STREAM_DELAY*1000:.0f}ms/char)")
    print(f"[OK] Logging: logs/ directory")

    logger.system_event("CLI mode ready")
    chat_loop(manager)


if __name__ == "__main__":
    main()
