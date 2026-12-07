"""阶段五：论文撰写 —— 路由端点"""

from pathlib import Path
from fastapi import APIRouter
from fastapi.responses import JSONResponse, PlainTextResponse

from ..config import SESSIONS_DIR
from ..database import get_session, update_session
from ..workflow_state import clear_downstream_state
from ..job_manager import job_manager
from ..services.writing_service import generate_outline, write_full_paper, peer_review_paper, rewrite_single_section, SECTION_NUMBERS
from ..websocket.manager import ws_manager
from ..websocket.events import create_event

router = APIRouter()


@router.post("/{session_id}/outline")
async def trigger_outline(session_id: str):
    session = await get_session(session_id)
    if not session: return JSONResponse({"error": "会话不存在"}, status_code=404)
    state = session.get("state", {})
    proposal = state.get("research_proposal_content", "")
    results = state.get("experiment_results")
    if not results or results.get("success") is False:
        return JSONResponse({"error": "请先完成实验或录入手动结果"}, status_code=409)

    async def _gen():
        outline = await generate_outline(proposal, results, session_id=session_id)
        s = await get_session(session_id); st = s.get("state", {}); st["paper_outline"] = outline
        st.pop("final_paper_content", None)
        st.pop("peer_review", None)
        await update_session(session_id, state=st, stage_status={**s["stage_status"], "5": "in_progress"})
        return outline

    job_id = await job_manager.create_job(_gen)
    return {"job_id": job_id}


@router.get("/{session_id}/outline/{job_id}/status")
async def outline_status(session_id: str, job_id: str): return job_manager.get_status(job_id)

@router.get("/{session_id}/outline/{job_id}/result")
async def outline_result(session_id: str, job_id: str):
    r = job_manager.get_result(job_id)
    if r is None: return JSONResponse({"error": "未完成"}, status_code=404)
    return r


@router.post("/{session_id}/write-paper")
async def trigger_write_paper(session_id: str):
    session = await get_session(session_id)
    if not session: return JSONResponse({"error": "会话不存在"}, status_code=404)
    state = session.get("state", {})
    outline = state.get("paper_outline", {})
    proposal = state.get("research_proposal_content", "")
    results = state.get("experiment_results")
    if not results or results.get("success") is False:
        return JSONResponse({"error": "请先完成实验或录入手动结果"}, status_code=409)
    papers = state.get("final_papers", [])

    async def _gen():
        await ws_manager.broadcast(session_id, create_event("progress", 5, "writing", "正在撰写论文..."))
        sections = await write_full_paper(outline, proposal, results, papers, session_id=session_id)
        s = await get_session(session_id); st = s.get("state", {}); st["final_paper_content"] = sections
        st.pop("peer_review", None)
        await update_session(session_id, state=st, stage_status={**s["stage_status"], "5": "in_progress"})
        return sections

    job_id = await job_manager.create_job(_gen)
    return {"job_id": job_id}


@router.get("/{session_id}/write-paper/{job_id}/status")
async def write_status(session_id: str, job_id: str): return job_manager.get_status(job_id)

@router.get("/{session_id}/write-paper/{job_id}/result")
async def write_result(session_id: str, job_id: str):
    r = job_manager.get_result(job_id)
    if r is None: return JSONResponse({"error": "未完成"}, status_code=404)
    return r


@router.get("/{session_id}/write-paper/download")
async def download_paper(session_id: str):
    session = await get_session(session_id)
    if not session: return JSONResponse({"error": "会话不存在"}, status_code=400)
    state = session.get("state", {})
    sections = state.get("final_paper_content", {})
    if not sections: return JSONResponse({"error": "未生成"}, status_code=400)

    paper = "\n\n".join(
        f"# {SECTION_NUMBERS.get(k, '') + ' ' if SECTION_NUMBERS.get(k, '') else ''}{k}\n\n{v}"
        for k, v in sections.items()
    )

    # 保存到会话输出文件夹
    outputs_dir = SESSIONS_DIR / session_id / "outputs"
    outputs_dir.mkdir(parents=True, exist_ok=True)
    (outputs_dir / "paper.md").write_text(paper, encoding="utf-8")

    return PlainTextResponse(paper, media_type="text/markdown",
                             headers={"Content-Disposition": "attachment; filename=paper.md"})


@router.post("/{session_id}/peer-review")
async def trigger_peer_review(session_id: str):
    session = await get_session(session_id)
    if not session: return JSONResponse({"error": "会话不存在"}, status_code=404)
    state = session.get("state", {})
    sections = state.get("final_paper_content", {})

    async def _gen():
        review = await peer_review_paper(sections, session_id=session_id)
        s = await get_session(session_id); st = s.get("state", {})
        st["peer_review"] = review
        stage_status = s.get("stage_status", {}); stage_status["5"] = "completed"
        await update_session(session_id, state=st, stage_status=stage_status)
        return review

    job_id = await job_manager.create_job(_gen)
    return {"job_id": job_id}


@router.get("/{session_id}/peer-review/{job_id}/status")
async def review_status(session_id: str, job_id: str): return job_manager.get_status(job_id)

@router.get("/{session_id}/peer-review/{job_id}/result")
async def review_result(session_id: str, job_id: str):
    r = job_manager.get_result(job_id)
    if r is None: return JSONResponse({"error": "未完成"}, status_code=404)
    return r


@router.post("/{session_id}/rewrite-section")
async def trigger_rewrite_section(session_id: str, request: dict):
    """重新撰写单个章节"""
    session = await get_session(session_id)
    if not session: return JSONResponse({"error": "会话不存在"}, status_code=404)
    state = session.get("state", {})
    section_heading = request.get("section_heading", "")
    if not section_heading: return JSONResponse({"error": "请指定章节名称"}, status_code=400)

    outline = state.get("paper_outline", {})
    proposal = state.get("research_proposal_content", "")
    results = state.get("experiment_results")
    if not results or results.get("success") is False:
        return JSONResponse({"error": "请先完成实验或录入手动结果"}, status_code=409)
    papers = state.get("final_papers", [])
    current_content = state.get("final_paper_content", {})

    async def _gen():
        new_content = await rewrite_single_section(
            section_heading, current_content, outline, proposal, results, papers, session_id
        )
        s = await get_session(session_id); st = s.get("state", {})
        sections = dict(st.get("final_paper_content", {}))
        sections[section_heading] = new_content
        st["final_paper_content"] = sections
        st.pop("peer_review", None)
        await update_session(session_id, state=st, stage_status={**s["stage_status"], "5": "in_progress"})
        await ws_manager.broadcast(session_id, create_event(
            "text", 5, "writing", f"已重新撰写「{section_heading}」", {"section": section_heading}
        ))
        return {section_heading: new_content}

    job_id = await job_manager.create_job(_gen)
    return {"job_id": job_id}


@router.get("/{session_id}/rewrite-section/{job_id}/status")
async def rewrite_section_status(session_id: str, job_id: str): return job_manager.get_status(job_id)

@router.get("/{session_id}/rewrite-section/{job_id}/result")
async def rewrite_section_result(session_id: str, job_id: str):
    r = job_manager.get_result(job_id)
    if r is None: return JSONResponse({"error": "未完成"}, status_code=404)
    return r


@router.post("/{session_id}/backtrack")
async def backtrack(session_id: str, request: dict):
    """回溯到指定阶段"""
    target = request.get("stage", 1)
    if target < 1 or target > 4: return JSONResponse({"error": "无效阶段"}, status_code=400)

    session = await get_session(session_id)
    if not session: return JSONResponse({"error": "会话不存在"}, status_code=404)

    state = session.get("state", {})
    clear_downstream_state(state, max(target, 2))
    stage_status = session.get("stage_status", {})
    for s in range(target, 6): stage_status[str(s)] = "pending"
    await update_session(session_id, state=state, stage_status=stage_status, current_stage=target)

    await ws_manager.broadcast(session_id, create_event(
        "stage_change", target, "backtrack", f"已回溯到阶段 {target}"))
    return {"message": f"已回溯到阶段 {target}", "current_stage": target}
