"""仪表盘事件类型定义"""

from datetime import datetime
from typing import Literal, Any


def create_event(
    event_type: Literal["progress", "text", "tool_call", "decision", "error", "stage_change", "paper_list", "paper_pdf", "paper_curation"],
    stage: int,
    module: str,
    message: str,
    details: dict[str, Any] | None = None,
) -> dict:
    """创建标准 DashboardEvent"""
    return {
        "type": event_type,
        "timestamp": datetime.now().isoformat(),
        "stage": stage,
        "module": module,
        "message": message,
        "details": details or {},
    }
