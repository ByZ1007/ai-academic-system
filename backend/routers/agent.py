"""Agent 编排层端点：任务计划（读取真实会话进度）、工具清单、调用日志与显式工具执行。

默认仍是零副作用：GET /tools、GET /tool-calls、POST /plan 都只读。
只有 POST /execute 且请求体带 confirm=true 时才会真正调用 LangChain StructuredTool。
"""

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from ..agent import list_tools, run_agent_workflow
from ..agent.executor import executable_tools, execute_tool, validate_tool
from ..agent.state import load_session_progress
from ..database import get_tool_call_log

router = APIRouter()


@router.get("/tools")
async def agent_tools():
    """列出已注册为 LangChain StructuredTool 的真实后端能力，并标注可执行范围。"""
    tools = list_tools()
    return {
        "count": len(tools),
        "tools": tools,
        "executable": executable_tools(),
    }


@router.post("/plan")
async def agent_plan(request: dict = {}):
    """根据研究目标生成 TaskPlan；传入 session_id 时按真实会话状态推导进度与审批。"""
    goal = str(request.get("goal", "")).strip()
    if not goal:
        return {"error": "goal 不能为空"}

    session_id = request.get("session_id")
    session, derived_completed, derived_approved = await load_session_progress(session_id)
    # 显式传入的值与真实状态取并集：既能继续演示规划，也不覆盖线上进度
    completed = set(request.get("completed") or ()) | derived_completed
    approved = set(request.get("approved") or ()) | derived_approved
    tool_call_log = (
        await get_tool_call_log(session_id, limit=20) if session_id else []
    )

    result = run_agent_workflow(
        goal,
        session_id=session_id,
        approved=approved,
        completed=completed,
        tool_call_log=tool_call_log,
    )
    result["approval_points"] = [
        step for step in result["plan"]["steps"] if step["requires_approval"]
    ]
    result["state_source"] = "session" if session is not None else "request"
    result["derived_completed"] = sorted(completed)
    result["derived_approved"] = sorted(approved)
    return result


@router.get("/tool-calls")
async def agent_tool_calls(session_id: str = "", limit: int = 20):
    """返回真实发生过的工具调用记录，供仪表盘 / 审计使用。"""
    log = await get_tool_call_log(session_id, limit=limit)
    return {"session_id": session_id, "count": len(log), "calls": log}


@router.post("/execute")
async def agent_execute(request: dict = {}):
    """显式执行一个已注册工具：必须 confirm=true，且禁止执行本地实验代码。"""
    if request.get("confirm") is not True:
        return JSONResponse(
            {"error": "工具执行需要显式 confirm=true（默认只读旁路）"}, status_code=400
        )
    tool_name = str(request.get("tool", "")).strip()
    try:
        validate_tool(tool_name)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)

    return await execute_tool(
        tool_name,
        payload=str(request.get("payload") or "{}"),
        session_id=str(request.get("session_id") or ""),
    )
