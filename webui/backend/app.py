"""
Web 后端应用封装：BackendApp 类。
支持：
  - Web 后端应用封装
  - API 路由管理
  - 会话管理
  - 与 AgentManager 集成
"""

import json
import uuid
import time
from typing import Any, Optional

from utils.logger import get_trace_logger


class SessionManager:
    """
    会话管理器：管理用户会话的创建、查找和清理。
    """

    def __init__(self, max_sessions: int = 100, session_ttl: int = 3600):
        self._sessions: dict[str, dict] = {}
        self.max_sessions = max_sessions
        self.session_ttl = session_ttl  # 会话过期时间（秒）

    def create_session(self, user_id: str = None) -> str:
        """创建新会话，返回 session_id"""
        # 清理过期会话
        self._cleanup_expired()

        session_id = uuid.uuid4().hex[:16]
        self._sessions[session_id] = {
            "session_id": session_id,
            "user_id": user_id,
            "created_at": time.time(),
            "last_active": time.time(),
            "conversation_history": [],
            "metadata": {},
        }
        return session_id

    def get_session(self, session_id: str) -> Optional[dict]:
        """获取会话信息"""
        session = self._sessions.get(session_id)
        if session is None:
            return None
        # 检查是否过期
        if time.time() - session["last_active"] > self.session_ttl:
            del self._sessions[session_id]
            return None
        session["last_active"] = time.time()
        return session

    def update_session(self, session_id: str, updates: dict) -> bool:
        """更新会话信息"""
        session = self.get_session(session_id)
        if session is None:
            return False
        session.update(updates)
        session["last_active"] = time.time()
        return True

    def delete_session(self, session_id: str) -> bool:
        """删除会话"""
        if session_id in self._sessions:
            del self._sessions[session_id]
            return True
        return False

    def add_message(self, session_id: str, role: str, content: str) -> bool:
        """向会话添加消息"""
        session = self.get_session(session_id)
        if session is None:
            return False
        session["conversation_history"].append({
            "role": role,
            "content": content,
            "timestamp": time.time(),
        })
        return True

    def get_history(self, session_id: str) -> list[dict]:
        """获取会话的消息历史"""
        session = self.get_session(session_id)
        if session is None:
            return []
        return session["conversation_history"]

    def _cleanup_expired(self):
        """清理过期会话"""
        now = time.time()
        expired = [
            sid for sid, s in self._sessions.items()
            if now - s["last_active"] > self.session_ttl
        ]
        for sid in expired:
            del self._sessions[sid]

        # 如果会话数超过上限，移除最旧的
        if len(self._sessions) > self.max_sessions:
            sorted_sessions = sorted(
                self._sessions.items(), key=lambda x: x[1]["last_active"]
            )
            for sid, _ in sorted_sessions[:len(self._sessions) - self.max_sessions]:
                del self._sessions[sid]

    @property
    def session_count(self) -> int:
        return len(self._sessions)

    def list_sessions(self) -> list[dict]:
        """列出所有活跃会话"""
        self._cleanup_expired()
        return list(self._sessions.values())


class APIRouter:
    """
    API 路由管理器：注册和分发 API 路由。
    """

    def __init__(self):
        self._routes: dict[str, dict] = {}

    def add_route(self, path: str, handler, methods: list[str] = None, description: str = ""):
        """注册 API 路由"""
        self._routes[path] = {
            "path": path,
            "handler": handler,
            "methods": methods or ["GET", "POST"],
            "description": description,
        }

    def get_route(self, path: str) -> Optional[dict]:
        """获取路由信息"""
        return self._routes.get(path)

    def list_routes(self) -> list[dict]:
        """列出所有已注册的路由"""
        return list(self._routes.values())

    def dispatch(self, path: str, method: str = "GET", **kwargs) -> Any:
        """分发请求到对应的路由处理器"""
        route = self._routes.get(path)
        if route is None:
            return {"error": f"路由不存在: {path}"}
        if method not in route["methods"]:
            return {"error": f"方法不允许: {method}"}
        return route["handler"](**kwargs)


class BackendApp:
    """
    Web 后端应用封装。
    集成 AgentManager、会话管理、API 路由等功能。
    """

    def __init__(self, agent_manager=None):
        self.logger = get_trace_logger()
        self.session_manager = SessionManager()
        self.api_router = APIRouter()
        self.agent_manager = agent_manager

        # 注册默认 API 路由
        self._register_default_routes()

    def _register_default_routes(self):
        """注册默认的 API 路由"""
        self.api_router.add_route(
            "/api/chat",
            handler=self._handle_chat,
            methods=["POST"],
            description="处理聊天消息",
        )
        self.api_router.add_route(
            "/api/sessions",
            handler=self._handle_list_sessions,
            methods=["GET"],
            description="列出所有会话",
        )
        self.api_router.add_route(
            "/api/sessions/create",
            handler=self._handle_create_session,
            methods=["POST"],
            description="创建新会话",
        )
        self.api_router.add_route(
            "/api/sessions/delete",
            handler=self._handle_delete_session,
            methods=["POST"],
            description="删除会话",
        )
        self.api_router.add_route(
            "/api/health",
            handler=self._handle_health,
            methods=["GET"],
            description="健康检查",
        )
        self.api_router.add_route(
            "/api/info",
            handler=self._handle_info,
            methods=["GET"],
            description="获取系统信息",
        )

    def set_agent_manager(self, agent_manager):
        """设置 AgentManager 实例"""
        self.agent_manager = agent_manager

    # ── API 处理器 ──

    def _handle_chat(self, session_id: str = None, message: str = "", **kwargs) -> dict:
        """处理聊天消息"""
        if not message:
            return {"error": "消息不能为空"}

        # 如果没有 session_id，创建新会话
        if not session_id:
            session_id = self.session_manager.create_session()

        session = self.session_manager.get_session(session_id)
        if session is None:
            session_id = self.session_manager.create_session()
            session = self.session_manager.get_session(session_id)

        # 记录用户消息
        self.session_manager.add_message(session_id, "user", message)

        # 调用 AgentManager
        if self.agent_manager is None:
            response = "AgentManager 未初始化，请先配置 API Key。"
        else:
            try:
                result = self.agent_manager.run(message)
                response = result["response"]

                # 如果是多 Agent 任务，附加计划信息
                if result.get("decomposed"):
                    plan_info = {
                        "plan": result.get("plan", []),
                        "tasks": result.get("tasks", []),
                    }
                    self.session_manager.update_session(
                        session_id,
                        {"last_plan": plan_info},
                    )
            except Exception as e:
                self.logger.error(f"Chat API error: {e}")
                response = f"处理请求时出错: {e}"

        # 记录助手回复
        self.session_manager.add_message(session_id, "assistant", response)

        return {
            "session_id": session_id,
            "response": response,
        }

    def _handle_list_sessions(self, **kwargs) -> dict:
        """列出所有会话"""
        sessions = self.session_manager.list_sessions()
        return {
            "sessions": [
                {
                    "session_id": s["session_id"],
                    "created_at": s["created_at"],
                    "message_count": len(s["conversation_history"]),
                }
                for s in sessions
            ]
        }

    def _handle_create_session(self, user_id: str = None, **kwargs) -> dict:
        """创建新会话"""
        session_id = self.session_manager.create_session(user_id)
        return {"session_id": session_id}

    def _handle_delete_session(self, session_id: str = "", **kwargs) -> dict:
        """删除会话"""
        success = self.session_manager.delete_session(session_id)
        return {"success": success}

    def _handle_health(self, **kwargs) -> dict:
        """健康检查"""
        return {
            "status": "ok",
            "agent_manager": self.agent_manager is not None,
            "sessions": self.session_manager.session_count,
        }

    def _handle_info(self, **kwargs) -> dict:
        """获取系统信息"""
        info = {
            "api_routes": len(self.api_router.list_routes()),
            "sessions": self.session_manager.session_count,
            "agent_manager": str(self.agent_manager) if self.agent_manager else None,
        }
        return info

    # ── 便捷方法 ──

    def chat(self, message: str, session_id: str = None) -> dict:
        """
        便捷方法：发送聊天消息。
        等同于调用 /api/chat 路由。
        """
        return self._handle_chat(session_id=session_id, message=message)

    def __repr__(self):
        return (
            f"BackendApp(routes={len(self.api_router.list_routes())}, "
            f"sessions={self.session_manager.session_count}, "
            f"agent={'loaded' if self.agent_manager else 'none'})"
        )
