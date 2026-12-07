"""Pydantic 模型 —— 仪表盘事件"""

from pydantic import BaseModel
from typing import Literal, Any


class DashboardEvent(BaseModel):
    type: Literal["progress", "text", "tool_call", "decision", "error", "stage_change"]
    timestamp: str
    stage: int
    module: str
    message: str
    details: dict[str, Any] = {}
