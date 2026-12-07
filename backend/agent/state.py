"""把真实会话状态映射为 TaskPlan 的完成进度与人工审批结果。

让「复杂任务规划」不再只是静态模板：/api/agent/plan 传入 session_id 时，
会读取 sessions.state_json 中真实存在的阶段产物与审批标志，推导出
哪些步骤已完成、哪些审批关卡已通过，进而影响 ready / blocked / awaiting_approval。
"""

from __future__ import annotations

from ..database import get_session

# TaskPlan 步骤 → 真实 state 字段（任一字段有内容即视为该步骤已完成）
_STEP_STATE_FIELDS: dict[str, tuple[str, ...]] = {
    "collect_papers": ("uploaded_papers", "final_papers"),
    "search_literature": ("downloaded_papers",),
    "select_direction": ("selected_topic",),
    "analyze_literature": ("knowledge_graph",),
    "write_review": ("literature_review_content",),
    "identify_gaps": ("research_gaps",),
    "draft_proposal": ("research_proposal_content",),
    "plan_experiment": ("experiment_plan",),
    "run_experiment": ("experiment_results",),
    "write_paper": ("final_paper_content",),
    "peer_review": ("peer_review",),
}

# 规划层的人工审批 key → 真实 state 中的审批标志
_APPROVAL_STATE_FIELDS: dict[str, str] = {
    "selected_topic": "selected_topic",
    "research_proposal_approved": "research_proposal_approved",
    "experiment_plan_approved": "experiment_plan_approved",
}


def derive_progress(state: dict) -> tuple[set[str], set[str]]:
    """返回 (completed_step_ids, approved_keys)。"""
    state = state or {}
    completed = {
        step_id
        for step_id, fields in _STEP_STATE_FIELDS.items()
        if any(bool(state.get(field)) for field in fields)
    }
    approved = {
        key
        for key, field in _APPROVAL_STATE_FIELDS.items()
        if bool(state.get(field))
    }
    return completed, approved


async def load_session_progress(
    session_id: str | None,
) -> tuple[dict | None, set[str], set[str]]:
    """读取会话并推导进度。会话不存在或 DB 未初始化时安全降级为空集合。"""
    if not session_id:
        return None, set(), set()
    try:
        session = await get_session(session_id)
    except Exception:
        return None, set(), set()
    if not session:
        return None, set(), set()
    completed, approved = derive_progress(session.get("state", {}))
    return session, completed, approved
