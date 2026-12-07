"""本轮人机协同上下文：用户反馈 + 近期多轮对话历史。

用 contextvars 在异步任务内透传，避免给十几个 service / 路由逐个加参数。
`asyncio.create_task` 会复制当前上下文，因此每个 JobManager 任务拿到的是
自己那一轮的反馈与历史，不同会话、不同任务之间互不串扰。

设计意图：用户在对话框里说的每一句话，既要能驱动「重做哪个模块」（chat.py
的路由），也要真正进入该模块下一次生成的 prompt（本模块负责后者）。
"""

from __future__ import annotations

from contextvars import ContextVar
from typing import Any

_FEEDBACK: ContextVar[str] = ContextVar("chat_turn_feedback", default="")
_HISTORY: ContextVar[tuple[dict[str, str], ...]] = ContextVar(
    "chat_turn_history", default=()
)

MAX_HISTORY_MESSAGES = 6
MAX_HISTORY_CHARS = 300
MAX_FEEDBACK_CHARS = 2000


def set_turn_context(
    feedback: str = "", history: list[dict[str, Any]] | None = None
) -> None:
    """绑定本轮反馈与历史，供本任务内所有 LLM 入口读取。"""
    _FEEDBACK.set((feedback or "").strip()[:MAX_FEEDBACK_CHARS])
    trimmed = []
    for message in (history or [])[-MAX_HISTORY_MESSAGES:]:
        role = str(message.get("role", ""))
        if role not in ("user", "assistant"):
            continue
        content = str(message.get("content", ""))[:MAX_HISTORY_CHARS]
        trimmed.append({"role": role, "content": content})
    _HISTORY.set(tuple(trimmed))


def clear_turn_context() -> None:
    _FEEDBACK.set("")
    _HISTORY.set(())


def get_feedback() -> str:
    return _FEEDBACK.get()


def get_history() -> list[dict[str, str]]:
    return [dict(item) for item in _HISTORY.get()]


def build_context_block(include_feedback: bool = True, include_history: bool = True) -> str:
    """构造注入 system instructions 的上下文文本；无内容时返回空串。"""
    parts: list[str] = []
    if include_feedback:
        feedback = get_feedback()
        if feedback:
            parts.append(f"【用户本轮反馈（必须逐条落实）】\n{feedback}")
    if include_history:
        history = get_history()
        if history:
            lines = [
                f"{'用户' if m['role'] == 'user' else '助手'}：{m['content']}"
                for m in history
            ]
            parts.append("【近期多轮对话（按时间顺序，用于理解指代与延续要求）】\n" + "\n".join(lines))
    if not parts:
        return ""
    return "\n\n".join(parts) + "\n\n注意：用户最新要求优先于历史表述；不要复述本段说明。"
