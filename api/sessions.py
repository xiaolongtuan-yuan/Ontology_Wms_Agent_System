# api/sessions.py
"""多轮对话会话管理器 — 维护会话上下文与历史消息"""
from __future__ import annotations
from typing import Any, Dict, List
import uuid
import time


class SessionManager:
    """内存级会话管理器，维护每个 session 的对话历史"""

    def __init__(self, max_sessions: int = 100, ttl_seconds: int = 3600):
        self._sessions: Dict[str, Dict[str, Any]] = {}
        self._max_sessions = max_sessions
        self._ttl = ttl_seconds

    def create(self) -> str:
        """创建新会话，返回 session_id"""
        sid = str(uuid.uuid4())[:8]
        self._sessions[sid] = {
            "history": [],         # OpenAI messages 格式
            "created_at": time.time(),
            "last_access": time.time(),
            "query_count": 0,
        }
        self._evict()
        return sid

    def get(self, sid: str) -> Dict[str, Any] | None:
        """获取会话，不存在返回 None"""
        s = self._sessions.get(sid)
        if s:
            s["last_access"] = time.time()
        return s

    def append_history(self, sid: str, messages: List[Dict[str, Any]]):
        """追加对话历史到会话"""
        s = self.get(sid)
        if s is None:
            return
        existing = s["history"]
        existing_ids = set()
        for m in existing:
            cid = m.get("tool_call_id")
            if cid:
                existing_ids.add(cid)
        for m in messages:
            if m.get("role") == "system":
                continue
            if m.get("role") == "tool":
                if m.get("tool_call_id") in existing_ids:
                    continue
                existing_ids.add(m["tool_call_id"])
            existing.append(m)
        s["query_count"] += 1
        # 裁剪：保留最近 40 条消息
        if len(existing) > 40:
            s["history"] = existing[-40:]

    def close(self, sid: str):
        """关闭会话"""
        self._sessions.pop(sid, None)

    def _evict(self):
        """淘汰过期或超量的会话"""
        now = time.time()
        expired = [k for k, v in self._sessions.items() if now - v["last_access"] > self._ttl]
        for k in expired:
            self._sessions.pop(k, None)
        if len(self._sessions) > self._max_sessions:
            sorted_sessions = sorted(self._sessions.items(), key=lambda x: x[1]["last_access"])
            for k, _ in sorted_sessions[:len(self._sessions) - self._max_sessions]:
                self._sessions.pop(k, None)


# 全局单例
sessions = SessionManager()
