"""LangChain Core LCEL 编排链：规划 → 工具调度 → 人工审批关卡 → 汇总。

编排链本身只读：
  * 依据真实会话状态生成 TaskPlan 与「步骤 ↔ StructuredTool」绑定；
  * 不调用工具、不发起 LLM / 网络请求、不改写 WorkflowState；
  * 五阶段的实际执行仍走原有 /api/stageN 路由与 JobManager。

真实工具调用由显式入口 /api/agent/execute 触发（StructuredTool.ainvoke），
其调用日志会回灌到本链的汇总结果中，形成「计划 → 执行 → 可观测」闭环。
"""

from __future__ import annotations

from typing import Any

from langchain_core.runnables import RunnableLambda, RunnableSequence

from .executor import executable_tools
from .planner import build_task_plan
from .tools import as_langchain_tools


def _plan_step(ctx: dict[str, Any]) -> dict[str, Any]:
    plan = build_task_plan(
        ctx["goal"],
        session_id=ctx.get("session_id"),
        approved=ctx.get("approved"),
        completed=ctx.get("completed"),
    )
    return {
        **ctx,
        "plan": plan.to_dict(),
        "events": [{
            "type": "task_planning",
            "detail": f"已把研究目标拆解为 {len(plan.steps)} 个带依赖的任务",
        }],
    }


def _dispatch_step(ctx: dict[str, Any]) -> dict[str, Any]:
    tools = {tool.name: tool for tool in ctx["tools"]}
    executable = set(executable_tools())
    bindings: list[dict[str, Any]] = []
    for step in ctx["plan"]["steps"]:
        tool = tools.get(step["tool"])
        bindings.append({
            "step": step["id"],
            "stage": step["stage"],
            "tool": step["tool"],
            "langchain_tool": tool.name if tool is not None else None,
            "available": tool is not None,
            "executable": step["tool"] in executable,
            "status": step["status"],
            "executed": False,
        })
    return {
        **ctx,
        "dispatch": bindings,
        "events": ctx["events"] + [{
            "type": "tool_binding",
            "detail": f"已绑定 {sum(b['available'] for b in bindings)} 个 LangChain 工具（本链不执行）",
        }],
    }


def _approval_step(ctx: dict[str, Any]) -> dict[str, Any]:
    gates = [step for step in ctx["plan"]["steps"] if step["requires_approval"]]
    approved = ctx.get("approved") or set()
    pending = [
        gate["id"] for gate in gates
        if gate["approval_key"] not in approved and gate["status"] != "done"
    ]
    return {
        **ctx,
        "human_gates": {
            "total": len(gates),
            "pending": pending,
            "keys": [gate["approval_key"] for gate in gates],
            "policy": "未获人工批准的步骤不进入 ready，下游任务保持 blocked",
        },
        "events": ctx["events"] + [{
            "type": "human_in_the_loop",
            "detail": f"检测到 {len(gates)} 个人工审批关卡，待处理 {len(pending)} 个",
        }],
    }


def _summarize_step(ctx: dict[str, Any]) -> dict[str, Any]:
    tool_call_log = ctx.get("tool_call_log") or []
    return {
        "goal": ctx["goal"],
        "session_id": ctx.get("session_id"),
        "plan": ctx["plan"],
        "dispatch": ctx["dispatch"],
        "human_gates": ctx["human_gates"],
        "events": ctx["events"] + [{
            "type": "workflow_summary",
            "detail": f"编排完成（本链不执行工具；已观测到 {len(tool_call_log)} 次真实调用）",
        }],
        "tool_count": len(ctx["dispatch"]),
        "executable_steps": [b["step"] for b in ctx["dispatch"] if b["executable"]],
        "executed_tools": 0,
        "tool_calls_observed": len(tool_call_log),
        "tool_call_log": tool_call_log,
        "side_effects": False,
        "note": (
            "本链只产出计划、工具绑定与审批关卡；真实工具调用走 /api/agent/execute "
            "（StructuredTool.ainvoke），五阶段产物仍由 /api/stageN 路由与 JobManager 负责。"
        ),
    }


AGENT_WORKFLOW: RunnableSequence = RunnableSequence(
    RunnableLambda(_plan_step),
    RunnableLambda(_dispatch_step),
    RunnableLambda(_approval_step),
    RunnableLambda(_summarize_step),
)


def run_agent_workflow(
    goal: str,
    session_id: str | None = None,
    approved: set[str] | None = None,
    completed: set[str] | None = None,
    tool_call_log: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """运行编排链，返回可直接序列化的结果字典。"""
    ctx: dict[str, Any] = {
        "goal": goal.strip(),
        "session_id": session_id,
        "approved": set(approved or ()),
        "completed": set(completed or ()),
        "tool_call_log": list(tool_call_log or ()),
        "tools": as_langchain_tools(),
    }
    return AGENT_WORKFLOW.invoke(ctx)
