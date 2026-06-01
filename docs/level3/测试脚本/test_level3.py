"""
Level 3 测试脚本：Memory + RAG Agent
测试范围：ConversationStore / TextChunker / DocumentLoader / RAGModule / Agent(RAG)
运行方式：python -m pytest tests/test_level3.py -v
         或 python docs/level3/测试脚本/test_level3.py（独立运行）
"""

import sys
import os
import json
import shutil
import tempfile
import pytest

project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, project_root)

from core.conversation import Conversation
from memory.conversation_store import ConversationStore
from memory.rag import TextChunker, DocumentLoader, RAGModule, CHROMADB_AVAILABLE


class TestConversationStore:
    """ConversationStore 对话持久化测试"""

    def setup_method(self):
        self.temp_dir = tempfile.mkdtemp()
        self.store = ConversationStore(storage_dir=self.temp_dir)

    def teardown_method(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_save_and_load(self):
        conv = Conversation(system_prompt="test")
        conv.add_user_message("hello")
        conv.add_assistant_message("hi")
        session_id = self.store.save(conv)
        loaded = self.store.load(session_id)
        assert loaded.message_count == 3
        assert loaded.get_messages()[1]["content"] == "hello"

    def test_save_with_custom_id(self):
        conv = Conversation()
        conv.add_user_message("test")
        sid = self.store.save(conv, session_id="my_session")
        assert sid == "my_session"
        loaded = self.store.load("my_session")
        assert loaded.message_count == 1

    def test_load_nonexistent_session(self):
        with pytest.raises(FileNotFoundError):
            self.store.load("nonexistent")

    def test_list_sessions(self):
        conv1 = Conversation()
        conv1.add_user_message("a")
        self.store.save(conv1, session_id="s1")
        conv2 = Conversation()
        conv2.add_user_message("b")
        self.store.save(conv2, session_id="s2")
        sessions = self.store.list_sessions()
        assert len(sessions) == 2

    def test_delete_session(self):
        conv = Conversation()
        conv.add_user_message("test")
        sid = self.store.save(conv, session_id="to_delete")
        assert self.store.delete_session("to_delete") is True
        assert self.store.delete_session("nonexistent") is False

    def test_get_latest_session_id(self):
        conv = Conversation()
        conv.add_user_message("test")
        self.store.save(conv, session_id="latest_test")
        assert self.store.get_latest_session_id() == "latest_test"

    def test_get_latest_session_empty(self):
        assert self.store.get_latest_session_id() is None


class TestTextChunker:
    """TextChunker 文本切片测试"""

    def test_empty_text(self):
        chunker = TextChunker()
        chunks = chunker.chunk_text("")
        assert chunks == []

    def test_short_text(self):
        chunker = TextChunker(chunk_size=500)
        chunks = chunker.chunk_text("Hello world")
        assert len(chunks) == 1
        assert chunks[0]["content"] == "Hello world"

    def test_long_text_chunking(self):
        chunker = TextChunker(chunk_size=100, chunk_overlap=20, separator=" ")
        text = " ".join(f"word{i}" for i in range(100))
        chunks = chunker.chunk_text(text)
        assert len(chunks) >= 1

    def test_chunk_metadata(self):
        chunker = TextChunker()
        chunks = chunker.chunk_text("Hello", metadata={"source": "test.txt"})
        assert chunks[0]["metadata"]["source"] == "test.txt"

    def test_paragraph_splitting(self):
        chunker = TextChunker(chunk_size=200, separator="\n\n")
        text = "Paragraph 1\n\nParagraph 2\n\nParagraph 3"
        chunks = chunker.chunk_text(text)
        assert len(chunks) >= 1


class TestDocumentLoader:
    """DocumentLoader 文档加载测试"""

    def setup_method(self):
        self.temp_dir = tempfile.mkdtemp()

    def teardown_method(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_load_txt_file(self):
        filepath = os.path.join(self.temp_dir, "test.txt")
        with open(filepath, "w", encoding="utf-8") as f:
            f.write("Hello from test file")
        doc = DocumentLoader.load_file(filepath)
        assert doc["content"] == "Hello from test file"
        assert doc["metadata"]["filename"] == "test.txt"

    def test_load_md_file(self):
        filepath = os.path.join(self.temp_dir, "test.md")
        with open(filepath, "w", encoding="utf-8") as f:
            f.write("# Title\nContent")
        doc = DocumentLoader.load_file(filepath)
        assert "# Title" in doc["content"]

    def test_load_nonexistent_file(self):
        with pytest.raises(FileNotFoundError):
            DocumentLoader.load_file("/nonexistent/path.txt")

    def test_load_unsupported_type(self):
        filepath = os.path.join(self.temp_dir, "test.csv")
        with open(filepath, "w") as f:
            f.write("a,b,c")
        with pytest.raises(ValueError, match="不支持"):
            DocumentLoader.load_file(filepath)

    def test_load_directory(self):
        for name in ["a.txt", "b.md", "c.csv"]:
            with open(os.path.join(self.temp_dir, name), "w") as f:
                f.write("content of " + name)
        docs = DocumentLoader.load_directory(self.temp_dir)
        assert len(docs) == 2

    def test_load_nonexistent_directory(self):
        with pytest.raises(FileNotFoundError):
            DocumentLoader.load_directory("/nonexistent/dir")


@pytest.mark.skipif(not CHROMADB_AVAILABLE, reason="chromadb not installed")
class TestRAGModule:
    """RAGModule 知识库检索测试"""

    def setup_method(self):
        self.temp_dir = tempfile.mkdtemp()
        self.rag = RAGModule(
            persist_directory=os.path.join(self.temp_dir, "chroma"),
            collection_name="test_collection",
        )

    def teardown_method(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_add_text(self):
        count = self.rag.add_text("Python is a programming language.", metadata={"source": "test"})
        assert count >= 1
        assert self.rag.document_count >= 1

    def test_add_and_retrieve(self):
        self.rag.add_text(
            "ReAct is a paradigm that combines reasoning and acting in AI agents.",
            metadata={"filename": "react.txt"},
        )
        self.rag.add_text(
            "Python is a popular programming language for AI development.",
            metadata={"filename": "python.txt"},
        )
        results = self.rag.retrieve("What is ReAct?", top_k=1)
        assert len(results) >= 1
        assert "ReAct" in results[0]["content"]

    def test_retrieve_empty_knowledge_base(self):
        self.rag.clear()
        results = self.rag.retrieve("anything")
        assert results == []

    def test_get_context_for_query(self):
        self.rag.add_text(
            "Artificial Intelligence is a branch of computer science.",
            metadata={"filename": "ai.txt"},
        )
        context = self.rag.get_context_for_query("What is AI?")
        assert "Artificial Intelligence" in context
        assert "ai.txt" in context

    def test_get_context_empty(self):
        self.rag.clear()
        context = self.rag.get_context_for_query("anything")
        assert context == ""

    def test_add_document(self):
        filepath = os.path.join(self.temp_dir, "doc.txt")
        with open(filepath, "w", encoding="utf-8") as f:
            f.write("This is a test document about machine learning.")
        count = self.rag.add_document(filepath)
        assert count >= 1

    def test_add_directory(self):
        doc_dir = os.path.join(self.temp_dir, "docs")
        os.makedirs(doc_dir)
        for name in ["a.txt", "b.txt"]:
            with open(os.path.join(doc_dir, name), "w", encoding="utf-8") as f:
                f.write(f"Content of {name} about deep learning.")
        count = self.rag.add_directory(doc_dir)
        assert count >= 2

    def test_clear(self):
        self.rag.add_text("Some content", metadata={"filename": "test.txt"})
        assert self.rag.document_count > 0
        self.rag.clear()
        assert self.rag.document_count == 0

    def test_retrieve_top_k(self):
        for i in range(5):
            self.rag.add_text(
                f"Document number {i} about topic {i}.",
                metadata={"filename": f"doc_{i}.txt"},
            )
        results = self.rag.retrieve("Document", top_k=2)
        assert len(results) <= 2

    def test_repr(self):
        repr_str = repr(self.rag)
        assert "RAGModule" in repr_str
        assert "test_collection" in repr_str


class TestAgentRAGIntegration:
    """Agent RAG 集成测试（不需要真实 API）"""

    def test_agent_trim_messages(self):
        from core.agent import Agent, MAX_CONTEXT_MESSAGES
        conv = Conversation(system_prompt="test")
        for i in range(25):
            conv.add_user_message(f"msg {i}")
            conv.add_assistant_message(f"reply {i}")

        agent = Agent.__new__(Agent)
        agent.rag_module = None
        agent.conversation = conv
        trimmed = agent._trim_messages(conv.get_messages())
        assert len(trimmed) <= MAX_CONTEXT_MESSAGES

    def test_agent_trim_preserves_system(self):
        from core.agent import Agent
        conv = Conversation(system_prompt="system prompt")
        for i in range(25):
            conv.add_user_message(f"msg {i}")
            conv.add_assistant_message(f"reply {i}")

        agent = Agent.__new__(Agent)
        agent.rag_module = None
        agent.conversation = conv
        trimmed = agent._trim_messages(conv.get_messages())
        assert trimmed[0]["role"] == "system"
        assert trimmed[0]["content"] == "system prompt"

    def test_agent_build_messages_without_rag(self):
        from core.agent import Agent
        conv = Conversation(system_prompt="test")
        conv.add_user_message("hello")

        agent = Agent.__new__(Agent)
        agent.rag_module = None
        agent.conversation = conv
        messages = agent._build_messages_with_rag("hello")
        assert len(messages) == 2
        assert messages[0]["role"] == "system"


def run_standalone():
    """独立运行测试（不依赖 pytest）"""
    print("=" * 60)
    print("  Level 3 Test Report - Memory + RAG Agent")
    print("=" * 60)

    passed = 0
    failed = 0
    errors = []

    test_classes = [
        TestConversationStore,
        TestTextChunker,
        TestDocumentLoader,
        TestAgentRAGIntegration,
    ]
    if CHROMADB_AVAILABLE:
        test_classes.append(TestRAGModule)

    for test_class in test_classes:
        instance = test_class()
        methods = [m for m in dir(instance) if m.startswith("test_")]
        for method_name in methods:
            if method_name in ("setup_method", "teardown_method"):
                continue
            test_name = f"{test_class.__name__}.{method_name}"
            try:
                if hasattr(instance, "setup_method"):
                    instance.setup_method()
                getattr(instance, method_name)()
                print(f"  [PASS] {test_name}")
                passed += 1
            except Exception as e:
                print(f"  [FAIL] {test_name} - {e}")
                failed += 1
                errors.append((test_name, str(e)))
            finally:
                if hasattr(instance, "teardown_method"):
                    instance.teardown_method()

    print("\n" + "=" * 60)
    print(f"  Result: {passed} passed / {failed} failed / {passed + failed} total")
    if not CHROMADB_AVAILABLE:
        print("  NOTE: RAGModule tests skipped (chromadb not installed)")
    print("=" * 60)

    if errors:
        print("\nFailure details:")
        for name, err in errors:
            print(f"  - {name}: {err}")

    return failed == 0


if __name__ == "__main__":
    success = run_standalone()
    sys.exit(0 if success else 1)
