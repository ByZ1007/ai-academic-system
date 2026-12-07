"""真实工具调用执行器。

编排链本身保持只读（不执行工具），但系统提供显式的执行入口：
调用方确认后，这里通过 LangChain `StructuredTool.ainvoke()` 落到真实
backend 服务函数，并记录调用日志、向仪表盘广播 tool_call 事件。

安全边界：默认不执行；必须由 /api/agent/execute 显式 confirm；
禁止通过编排端点执行本地实验代码（会运行任意 Python 并 pip install）。
"""

from __future__ import annotations

import time

from ..database import log_tool_call
from ..websocket.events import create_event
from ..websocket.manager import ws_manager
from .tools import TOOL_REGISTRY, as_langchain_tools

# 明确禁止：execute_experiment_code 会 subprocess 运行 LLM 生成的代码
BLOCKED_TOOLS = frozenset({"execute_experiment_code"})
MAX_RESULT_PREVIEW = 800


def executable_tools() -> list[str]:
    return sorted(name for name in TOOL_REGISTRY if name not in BLOCKED_TOOLS)


def validate_tool(tool_name: str) -> None:
    if tool_name not in TOOL_REGISTRY:
        raise ValueError(f"未注册的工具：{tool_name}")
    if tool_name in BLOCKED_TOOLS:
        raise ValueError(f"工具 {tool_name} 涉及本地代码执行，禁止通过编排端点调用")


async def execute_tool(
    tool_name: str,
    payload: str = "{}",
    session_id: str = "",
    emit_event: bool = True,
) -> dict:
    """执行一次真实工具调用，返回可序列化的执行记录。"""
    validate_tool(tool_name)
    spec = TOOL_REGISTRY[tool_name]
    tools = {tool.name: tool for tool in as_langchain_tools()}
    tool = tools[tool_name]

    started = time.perf_counter()
    success = True
    try:
        result = await tool.ainvoke({
            "payload": payload or "{}",
            "session_id": session_id,
        })
        result_text = result if isinstance(result, str) else str(result)
    except Exception as exc:
        success = False
        result_text = f"调用失败：{exc}"
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    preview = result_text[:MAX_RESULT_PREVIEW]

    await log_tool_call(
        session_id=session_id or "",
        tool_name=tool_name,
        entrypoint=spec.entrypoint,
        payload=payload or "{}",
        result_preview=preview,
        success=success,
        elapsed_ms=elapsed_ms,
    )

    if emit_event and session_id:
        try:
            await ws_manager.broadcast(session_id, create_event(
                "tool_call",
                spec.stage,
                "agent_tool",
                f"[Agent] 工具调用 {tool_name}（{'成功' if success else '失败'}，{elapsed_ms}ms）",
                {
                    "tool": tool_name,
                    "entrypoint": spec.entrypoint,
                    "stage": spec.stage,
                    "success": success,
                    "elapsed_ms": elapsed_ms,
                    "result_preview": preview[:200],
                },
            ))
        except Exception:
            pass

    return {
        "tool": tool_name,
        "entrypoint": spec.entrypoint,
        "stage": spec.stage,
        "executed": True,
        "success": success,
        "elapsed_ms": elapsed_ms,
        "result": result_text,
    }
