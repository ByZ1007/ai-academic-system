"""Read-only project history, recovery and export from the saved session."""
import json
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

from fastapi import APIRouter, HTTPException, Response

from ..database import get_session, list_sessions

router = APIRouter(prefix="/api/projects")


def progress(session):
    state = session["state"]
    results = state.get("experiment_results")
    # Older completed projects may predate explicit approval flags.
    has_experiment = bool(state.get("experiment_plan") or results)
    checks = [
        bool(state.get("final_papers")),
        bool((state.get("knowledge_graph") or {}).get("nodes") and state.get("literature_review_content")),
        bool((state.get("research_proposal_approved") or has_experiment) and state.get("research_proposal_content")),
        bool(results and results.get("success", True)),
        bool(state.get("final_paper_content") and state.get("peer_review")),
    ]
    stage = 1
    statuses = {}
    for number, complete in enumerate(checks, start=1):
        statuses[str(number)] = "completed" if complete else "in_progress"
        stage = number
        if not complete:
            break
    return {"current_stage": stage, "stage_status": statuses}


@router.get("")
async def projects():
    return [
        {"id": row["id"], "name": row["state"].get("project_name") or row["id"],
         "updated_at": row["updated_at"], "paper_count": len(row["state"].get("uploaded_papers") or []),
         **progress(row)}
        for row in await list_sessions()
    ]


@router.get("/{session_id}")
async def resume_project(session_id: str):
    session = await get_session(session_id)
    if not session:
        raise HTTPException(404, "项目已不存在")
    return {**session, **progress(session)}


@router.get("/{session_id}/export")
async def export_project(session_id: str):
    session = await resume_project(session_id)
    state = session["state"]
    archive = BytesIO()
    with ZipFile(archive, "w", ZIP_DEFLATED) as bundle:
        papers = state.get("final_papers") or state.get("uploaded_papers") or []
        references = [{key: paper.get(key) for key in ("title", "authors", "year", "source_id", "abstract")}
                      for paper in papers if paper.get("data_source") != "fallback"]
        bundle.writestr("references.json", json.dumps(references, ensure_ascii=False, indent=2))
        for key, name in [
            ("literature_review_content", "literature_review.md"),
            ("research_proposal_content", "research_proposal.md"),
            ("experiment_design_content", "experiment_design.md"),
        ]:
            if state.get(key):
                bundle.writestr(name, state[key])
        for key in ("knowledge_graph", "research_gaps", "experiment_ideas", "experiment_results",
                    "paper_outline", "peer_review"):
            if state.get(key):
                bundle.writestr(key + ".json", json.dumps(state[key], ensure_ascii=False, indent=2))
        sections = state.get("final_paper_content")
        if sections:
            bundle.writestr("paper.md", "\n\n".join(f"# {key}\n\n{body}" for key, body in sections.items()))
    return Response(archive.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": "attachment; filename=research-outputs.zip"})
