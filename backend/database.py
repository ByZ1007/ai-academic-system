"""数据库层 —— SQLite 会话管理"""

import json
import aiosqlite
from datetime import datetime
from pathlib import Path
from .config import DATABASE_PATH

DB_PATH = DATABASE_PATH


async def init_db():
    """初始化数据库，创建表结构（会话、多轮对话历史、Agent 工具调用日志）"""
    async with aiosqlite.connect(str(DB_PATH)) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                current_stage INTEGER NOT NULL DEFAULT 1,
                stage_status TEXT NOT NULL DEFAULT '{}',
                state_json TEXT NOT NULL DEFAULT '{}'
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS chat_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        await db.execute("""
            CREATE INDEX IF NOT EXISTS idx_chat_messages_session
            ON chat_messages (session_id, id)
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS agent_tool_calls (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                tool_name TEXT NOT NULL,
                entrypoint TEXT NOT NULL,
                payload TEXT NOT NULL,
                result_preview TEXT NOT NULL,
                success INTEGER NOT NULL,
                elapsed_ms INTEGER NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        await db.execute("""
            CREATE INDEX IF NOT EXISTS idx_agent_tool_calls_session
            ON agent_tool_calls (session_id, id)
        """)
        await db.commit()


async def create_session(session_id: str, name: str = "") -> dict:
    """创建新会话"""
    now = datetime.now().isoformat()
    initial_state = {"project_name": name} if name else {}
    async with aiosqlite.connect(str(DB_PATH)) as db:
        await db.execute(
            "INSERT INTO sessions (id, created_at, updated_at, current_stage, stage_status, state_json) VALUES (?, ?, ?, 1, '{}', ?)",
            (session_id, now, now, json.dumps(initial_state, ensure_ascii=False)),
        )
        await db.commit()
    return {
        "id": session_id,
        "created_at": now,
        "current_stage": 1,
        "stage_status": {},
        "state": initial_state,
    }


async def get_session(session_id: str) -> dict | None:
    """获取会话信息"""
    async with aiosqlite.connect(str(DB_PATH)) as db:
        cursor = await db.execute(
            "SELECT id, created_at, updated_at, current_stage, stage_status, state_json FROM sessions WHERE id = ?",
            (session_id,),
        )
        row = await cursor.fetchone()
        if not row:
            return None
        return {
            "id": row[0],
            "created_at": row[1],
            "updated_at": row[2],
            "current_stage": row[3],
            "stage_status": json.loads(row[4]),
            "state": json.loads(row[5]),
        }


async def update_session(session_id: str, **kwargs):
    """更新会话字段"""
    now = datetime.now().isoformat()
    fields = []
    values = []
    for key, value in kwargs.items():
        if key in ("current_stage",):
            fields.append(f"{key} = ?")
            values.append(value)
        elif key == "stage_status":
            fields.append("stage_status = ?")
            values.append(json.dumps(value, ensure_ascii=False))
        elif key == "state":
            fields.append("state_json = ?")
            values.append(json.dumps(value, ensure_ascii=False))
    fields.append("updated_at = ?")
    values.append(now)
    values.append(session_id)

    async with aiosqlite.connect(str(DB_PATH)) as db:
        await db.execute(
            f"UPDATE sessions SET {', '.join(fields)} WHERE id = ?",
            values,
        )
        await db.commit()


async def list_sessions() -> list[dict]:
    """列出所有会话"""
    async with aiosqlite.connect(str(DB_PATH)) as db:
        cursor = await db.execute(
            "SELECT id, created_at, updated_at, current_stage, stage_status, state_json "
            "FROM sessions ORDER BY updated_at DESC"
        )
        rows = await cursor.fetchall()
        return [
            {
                "id": row[0],
                "created_at": row[1],
                "updated_at": row[2],
                "current_stage": row[3],
                "stage_status": json.loads(row[4]),
                "state": json.loads(row[5]),
            }
            for row in rows
        ]


async def delete_session(session_id: str):
    """删除会话，并清理该会话的对话历史与工具调用日志"""
    async with aiosqlite.connect(str(DB_PATH)) as db:
        await db.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
        await db.execute("DELETE FROM chat_messages WHERE session_id = ?", (session_id,))
        await db.execute("DELETE FROM agent_tool_calls WHERE session_id = ?", (session_id,))
        await db.commit()


# ─── 多轮对话历史 ───────────────────────────────────────────

async def add_chat_message(session_id: str, role: str, content: str) -> dict | None:
    """持久化一轮对话消息。日志型写入失败不阻断主流程。"""
    now = datetime.now().isoformat()
    try:
        async with aiosqlite.connect(str(DB_PATH)) as db:
            cursor = await db.execute(
                "INSERT INTO chat_messages (session_id, role, content, created_at) "
                "VALUES (?, ?, ?, ?)",
                (session_id, role, content, now),
            )
            await db.commit()
            return {"id": cursor.lastrowid, "role": role, "content": content, "timestamp": now}
    except Exception:
        return None


async def get_chat_history(session_id: str, limit: int = 20) -> list[dict]:
    """按时间顺序返回最近 limit 条消息（role/content/timestamp）。"""
    try:
        async with aiosqlite.connect(str(DB_PATH)) as db:
            cursor = await db.execute(
                "SELECT role, content, created_at FROM chat_messages "
                "WHERE session_id = ? ORDER BY id DESC LIMIT ?",
                (session_id, max(1, limit)),
            )
            rows = await cursor.fetchall()
        return [
            {"role": row[0], "content": row[1], "timestamp": row[2]}
            for row in reversed(rows)
        ]
    except Exception:
        return []


async def clear_chat_history(session_id: str) -> bool:
    try:
        async with aiosqlite.connect(str(DB_PATH)) as db:
            await db.execute("DELETE FROM chat_messages WHERE session_id = ?", (session_id,))
            await db.commit()
        return True
    except Exception:
        return False


# ─── Agent 工具调用日志 ──────────────────────────────────────

async def log_tool_call(
    session_id: str, tool_name: str, entrypoint: str, payload: str,
    result_preview: str, success: bool, elapsed_ms: int,
) -> dict | None:
    now = datetime.now().isoformat()
    try:
        async with aiosqlite.connect(str(DB_PATH)) as db:
            cursor = await db.execute(
                "INSERT INTO agent_tool_calls "
                "(session_id, tool_name, entrypoint, payload, result_preview, success, elapsed_ms, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (session_id, tool_name, entrypoint, payload, result_preview,
                 1 if success else 0, elapsed_ms, now),
            )
            await db.commit()
            return {"id": cursor.lastrowid, "tool_name": tool_name, "timestamp": now}
    except Exception:
        return None


async def get_tool_call_log(session_id: str, limit: int = 20) -> list[dict]:
    try:
        async with aiosqlite.connect(str(DB_PATH)) as db:
            cursor = await db.execute(
                "SELECT tool_name, entrypoint, result_preview, success, elapsed_ms, created_at "
                "FROM agent_tool_calls WHERE session_id = ? ORDER BY id DESC LIMIT ?",
                (session_id, max(1, limit)),
            )
            rows = await cursor.fetchall()
        return [
            {
                "tool": row[0], "entrypoint": row[1], "result_preview": row[2],
                "success": bool(row[3]), "elapsed_ms": row[4], "timestamp": row[5],
            }
            for row in reversed(rows)
        ]
    except Exception:
        return []
