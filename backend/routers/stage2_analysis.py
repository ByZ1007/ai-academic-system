"""阶段二：论文分析与综述 —— 路由端点"""

import asyncio
from contextlib import suppress
from time import monotonic
from fastapi import APIRouter
from fastapi.responses import JSONResponse, PlainTextResponse

from ..config import SESSIONS_DIR
from ..database import get_session, update_session
from ..workflow_state import clear_downstream_state
from ..job_manager import job_manager
from ..services.knowledge_graph import extract_knowledge_graph
from ..services.review_service import generate_literature_review, is_valid_review
from ..websocket.manager import ws_manager
from ..websocket.events import create_event

router = APIRouter()
_active_jobs: dict[tuple[str, str], str] = {}


async def _start_job(session_id, module, factory):
    """Deduplicate before scheduling; no await between checking and reserving a job."""
    key = (session_id, module)
    existing = _active_jobs.get(key)
    if existing and job_manager.get_status(existing)["status"] in {"pending", "running"}:
        return {"job_id": existing, "status": job_manager.get_status(existing)["status"]}

    async def run():
        started = monotonic()

        async def heartbeat():
            while True:
                await asyncio.sleep(10)
                elapsed = int(monotonic() - started)
                message = f"正在等待模型输出，已用时 {elapsed}s（超时后可手动重试）"
                job_manager.update_progress(job_id, 10, message)
                await ws_manager.broadcast(session_id, create_event(
                    "progress", 2, module, message, {"elapsed_seconds": elapsed, "status": "running"}))

        timer = asyncio.create_task(heartbeat())
        try:
            return await factory()
        except Exception as error:
            await ws_manager.broadcast(session_id, create_event(
                "error", 2, module, str(error), {"status": "failed"}))
            raise
        finally:
            timer.cancel()
            with suppress(asyncio.CancelledError):
                await timer
            if _active_jobs.get(key) == job_id:
                _active_jobs.pop(key, None)

    job_id = await job_manager.create_job(run)
    _active_jobs[key] = job_id
    return {"job_id": job_id, "status": "pending"}


def _result(job_id):
    status = job_manager.get_status(job_id)
    if status["status"] != "completed":
        code = 404 if status["status"] == "not_found" else 409
        return JSONResponse({"error": status["message"], "status": status["status"]}, status_code=code)
    return job_manager.get_result(job_id)


@router.post("/{session_id}/knowledge-graph")
async def trigger_knowledge_graph(session_id: str):
    """生成知识图谱"""
    session = await get_session(session_id)
    if not session:
        return JSONResponse({"error": "会话不存在"}, status_code=404)

    state = session.get("state", {})
    papers = state.get("final_papers", [])

    if not papers:
        return JSONResponse({"error": "请先在阶段一选择论文"}, status_code=400)

    async def _generate():
        await ws_manager.broadcast(session_id, create_event(
            "progress", 2, "knowledge_graph",
            f"正在从 {len(papers)} 篇论文中提取知识图谱...",
            {"paper_count": len(papers)}
        ))
        kg = await extract_knowledge_graph(papers, session_id=session_id)

        s = await get_session(session_id)
        if not s:
            raise ValueError("会话已删除")
        st = s.get("state", {})
        if st.get("final_papers") != papers:
            raise ValueError("选文已变更，请重新生成知识图谱")
        if st.get("knowledge_graph") and st["knowledge_graph"] != kg:
            clear_downstream_state(st, 3)
        st["knowledge_graph"] = kg
        stage_status = s.get("stage_status", {})
        complete = is_valid_review(st.get("literature_review_content") or "")
        stage_status["2"] = "completed" if complete else "in_progress"
        await update_session(session_id, state=st, stage_status=stage_status)

        await ws_manager.broadcast(session_id, create_event(
            "stage_change" if complete else "text", 2, "knowledge_graph",
            f"知识图谱提取完成: {len(kg.get('nodes', []))} 个实体, {len(kg.get('edges', []))} 条关系",
            {"nodes": len(kg.get("nodes", [])), "edges": len(kg.get("edges", [])), "status": "completed", "stage_completed": complete}
        ))
        return kg

    return await _start_job(session_id, "knowledge_graph", _generate)


@router.get("/{session_id}/knowledge-graph/{job_id}/status")
async def get_kg_status(session_id: str, job_id: str):
    return job_manager.get_status(job_id)


@router.get("/{session_id}/knowledge-graph/{job_id}/result")
async def get_kg_result(session_id: str, job_id: str):
    return _result(job_id)


@router.post("/{session_id}/literature-review")
async def trigger_literature_review(session_id: str):
    """生成文献综述"""
    session = await get_session(session_id)
    if not session:
        return JSONResponse({"error": "会话不存在"}, status_code=404)

    state = session.get("state", {})
    papers = state.get("final_papers", [])
    kg = state.get("knowledge_graph")

    if not papers:
        return JSONResponse({"error": "请先在阶段一选择论文"}, status_code=400)

    async def _generate():
        await ws_manager.broadcast(session_id, create_event(
            "progress", 2, "literature_review",
            f"正在撰写文献综述...",
            {"paper_count": len(papers)}
        ))
        review = await generate_literature_review(papers, kg, session_id=session_id)

        s = await get_session(session_id)
        if not s:
            raise ValueError("会话已删除")
        st = s.get("state", {})
        if st.get("final_papers") != papers:
            raise ValueError("选文已变更，请重新生成综述")
        if st.get("literature_review_content") != review:
            clear_downstream_state(st, 3)
        st["literature_review_content"] = review

        # 保存到会话输出文件夹（用户可直接打开所在文件夹查看）
        outputs_dir = SESSIONS_DIR / session_id / "outputs"
        outputs_dir.mkdir(parents=True, exist_ok=True)
        (outputs_dir / "literature_review.md").write_text(review, encoding="utf-8")

        # 标记阶段二完成
        stage_status = s.get("stage_status", {})
        complete = bool((st.get("knowledge_graph") or {}).get("nodes"))
        stage_status["2"] = "completed" if complete else "in_progress"
        await update_session(session_id, state=st, stage_status=stage_status)

        await ws_manager.broadcast(session_id, create_event(
            "stage_change" if complete else "text", 2, "literature_review",
            f"文献综述已生成 ({len(review)} 字符)",
            {"length": len(review), "status": "completed", "stage_completed": complete}
        ))
        return {"content": review, "length": len(review)}

    return await _start_job(session_id, "literature_review", _generate)


@router.get("/{session_id}/literature-review/{job_id}/status")
async def get_review_status(session_id: str, job_id: str):
    return job_manager.get_status(job_id)


@router.get("/{session_id}/literature-review/{job_id}/result")
async def get_review_result(session_id: str, job_id: str):
    return _result(job_id)


@router.get("/{session_id}/literature-review/download")
async def download_review(session_id: str):
    """下载文献综述为 Markdown 文件"""
    session = await get_session(session_id)
    if not session:
        return JSONResponse({"error": "会话不存在"}, status_code=404)

    state = session.get("state", {})
    content = state.get("literature_review_content", "")

    if not is_valid_review(content):
        return JSONResponse({"error": "尚未生成文献综述"}, status_code=400)

    return PlainTextResponse(content, media_type="text/markdown",
                             headers={"Content-Disposition": "attachment; filename=literature_review.md"})
