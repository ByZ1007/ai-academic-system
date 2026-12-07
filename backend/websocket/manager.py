"""WebSocket 连接管理器 —— 按会话广播事件"""

from fastapi import WebSocket

from .events import create_event


class ConnectionManager:
    """管理 WebSocket 连接，支持按 session_id 广播"""

    def __init__(self):
        self._connections: dict[str, list[WebSocket]] = {}

    async def connect(self, session_id: str, websocket: WebSocket):
        """接受 WebSocket 连接并注册"""
        await websocket.accept()
        if session_id not in self._connections:
            self._connections[session_id] = []
        self._connections[session_id].append(websocket)

        # 发送欢迎事件
        event = create_event(
            "stage_change", 0, "system",
            f"仪表盘已连接 (会话: {session_id[:8]}...)",
            {"session_id": session_id, "connections": len(self._connections[session_id])}
        )
        try:
            await websocket.send_json(event)
        except Exception:
            pass

    def disconnect(self, session_id: str, websocket: WebSocket):
        """移除 WebSocket 连接"""
        if session_id in self._connections:
            try:
                self._connections[session_id].remove(websocket)
            except ValueError:
                pass
            if not self._connections[session_id]:
                del self._connections[session_id]

    async def broadcast(self, session_id: str, event: dict):
        """向指定会话的所有客户端广播事件"""
        if session_id not in self._connections:
            return

        disconnected = []
        for ws in self._connections[session_id]:
            try:
                await ws.send_json(event)
            except Exception:
                disconnected.append(ws)

        for ws in disconnected:
            self.disconnect(session_id, ws)

    async def broadcast_to_all(self, event: dict):
        """向所有会话广播事件"""
        for session_id in list(self._connections.keys()):
            await self.broadcast(session_id, event)

    def get_connection_count(self, session_id: str) -> int:
        """获取某会话的连接数"""
        return len(self._connections.get(session_id, []))


# 全局单例
ws_manager = ConnectionManager()
