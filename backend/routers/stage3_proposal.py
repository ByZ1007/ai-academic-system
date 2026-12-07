"""阶段三：研究方案撰写 —— 路由端点"""

from pathlib import Path
from fastapi import APIRouter
from fastapi.responses import JSONResponse, PlainTextResponse

from ..config import SESSIONS_DIR
from ..database import get_session, update_session
from ..workflow_state import clear_downstream_state
from ..job_manager import job_manager
from ..services.proposal_service import identify_research_gaps, generate_experiment_ideas, generate_research_proposal

router = APIRouter()


@router.post("/{session_id}/research-gaps")
async def trigger_gaps(session_id: str):
    session = await get_session(session_id)
    if not session: return JSONResponse({"error": "会话不存在"}, status_code=404)

    state = session.get("state", {})
    papers = state.get("final_papers", [])
    review = state.get("literature_review_content", "")
    kg = state.get("knowledge_graph")

    async def _gen():
        gaps = await identify_research_gaps(papers, review, kg, session_id=session_id)
        s = await get_session(session_id); st = s.get("state", {}); st["research_gaps"] = gaps
        await update_session(session_id, state=st)
        return gaps

    job_id = await job_manager.create_job(_gen)
    return {"job_id": job_id}

@router.get("/{session_id}/research-gaps/{job_id}/status")
async def gaps_status(session_id: str, job_id: str): return job_manager.get_status(job_id)

@router.get("/{session_id}/research-gaps/{job_id}/result")
async def gaps_result(session_id: str, job_id: str):
    r = job_manager.get_result(job_id)
    if r is None: return JSONResponse({"error": "未完成"}, status_code=404)
    return {"gaps": r}


@router.post("/{session_id}/experiment-ideas")
async def trigger_ideas(session_id: str, request: dict):
    session = await get_session(session_id)
    if not session: return JSONResponse({"error": "会话不存在"}, status_code=404)

    state = session.get("state", {})
    gap = request.get("gap", {})

    async def _gen():
        ideas = await generate_experiment_ideas(gap, state.get("final_papers", []), session_id=session_id)
        s = await get_session(session_id); st = s.get("state", {}); st["experiment_ideas"] = ideas; st["selected_gap"] = gap
        await update_session(session_id, state=st)
        return ideas

    job_id = await job_manager.create_job(_gen)
    return {"job_id": job_id}

@router.get("/{session_id}/experiment-ideas/{job_id}/status")
async def ideas_status(session_id: str, job_id: str): return job_manager.get_status(job_id)

@router.get("/{session_id}/experiment-ideas/{job_id}/result")
async def ideas_result(session_id: str, job_id: str):
    r = job_manager.get_result(job_id)
    if r is None: return JSONResponse({"error": "未完成"}, status_code=404)
    return {"ideas": r}


@router.post("/{session_id}/research-proposal")
async def trigger_proposal(session_id: str, request: dict):
    session = await get_session(session_id)
    if not session: return JSONResponse({"error": "会话不存在"}, status_code=404)

    state = session.get("state", {})
    gap = state.get("selected_gap", request.get("gap", {}))
    idea = request.get("idea", {})
    state["research_proposal_feedback"] = request.get("revision_feedback", "")
    state["research_proposal_approved"] = False
    await update_session(session_id, state=state)
    papers = state.get("final_papers", [])
    review = state.get("literature_review_content", "")

    async def _gen():
        content = await generate_research_proposal(
            gap, idea, papers, review, session_id=session_id,
            revision_feedback=request.get("revision_feedback", ""),
        )
        s = await get_session(session_id)
        st = s.get("state", {})
        clear_downstream_state(st, 4)
        st["research_proposal_content"] = content
        st["selected_experiment"] = idea
        st["research_proposal_approved"] = False

        # 保存到会话输出文件夹
        outputs_dir = SESSIONS_DIR / session_id / "outputs"
        outputs_dir.mkdir(parents=True, exist_ok=True)
        (outputs_dir / "research_proposal.md").write_text(content, encoding="utf-8")

        stage_status = s.get("stage_status", {})
        stage_status["3"] = "awaiting_input"
        await update_session(session_id, state=st, stage_status=stage_status)
        return {"content": content}

    job_id = await job_manager.create_job(_gen)
    return {"job_id": job_id}

@router.get("/{session_id}/research-proposal/{job_id}/status")
async def proposal_status(session_id: str, job_id: str): return job_manager.get_status(job_id)

@router.get("/{session_id}/research-proposal/{job_id}/result")
async def proposal_result(session_id: str, job_id: str):
    r = job_manager.get_result(job_id)
    if r is None: return JSONResponse({"error": "未完成"}, status_code=404)
    return r

@router.get("/{session_id}/research-proposal/download")
async def download_proposal(session_id: str):
    session = await get_session(session_id)
    state = session.get("state", {}) if session else {}
    content = state.get("research_proposal_content", "")
    if not content: return JSONResponse({"error": "未生成"}, status_code=400)
    return PlainTextResponse(content, media_type="text/markdown",
                             headers={"Content-Disposition": "attachment; filename=research_proposal.md"})


@router.get("/{session_id}/research-proposal/approval")
async def proposal_approval_status(session_id: str):
    session = await get_session(session_id)
    if not session: return JSONResponse({"error": "会话不存在"}, status_code=404)
    return {"approved": bool(session.get("state", {}).get("research_proposal_approved"))}


@router.post("/{session_id}/research-proposal/approval")
async def approve_proposal(session_id: str):
    session = await get_session(session_id)
    if not session: return JSONResponse({"error": "会话不存在"}, status_code=404)
    state = session.get("state", {})
    if not state.get("research_proposal_content"):
        return JSONResponse({"error": "请先生成研究方案"}, status_code=400)
    state["research_proposal_approved"] = True
    await update_session(session_id, state=state, stage_status={**session["stage_status"], "3": "completed"}, current_stage=4)
    return {"approved": True}
