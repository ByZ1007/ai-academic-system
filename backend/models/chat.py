"""Pydantic 模型 —— 对话消息"""

from pydantic import BaseModel


class ChatMessage(BaseModel):
    role: str  # "user" | "assistant"
    content: str
    timestamp: str = ""


class ChatRequest(BaseModel):
    message: str
    stage: int
    module: str  # 当前模块标识


class ChatResponse(BaseModel):
    reply: str
    action: str | None = None  # "regenerate" | None
    target_module: str | None = None
