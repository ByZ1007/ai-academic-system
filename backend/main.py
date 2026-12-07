"""AI 科研辅助系统 —— FastAPI 应用入口"""

import uuid
from contextlib import asynccontextmanager
from fastapi import FastAPI, WebSocket, Request, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, FileResponse

from .config import CORS_ORIGINS, OPENAI_API_KEY
import os
import shutil
from pathlib import Path
from .config import SESSIONS_DIR
from .database import init_db, create_session, get_session, update_session, list_sessions, delete_session
from .job_manager import job_manager
from .websocket.manager import ws_manager
from .websocket.events import create_event


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    yield


app = FastAPI(
    title="AI 科研辅助系统",
    description="基于大模型的科研辅助平台 —— 论文检索、综述、方案、实验、撰写",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ─── 全局异常处理 ─────────────────────────────────────────

@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    return JSONResponse(
        status_code=500,
        content={"error": "服务器内部错误", "detail": str(exc)},
    )


# ─── WebSocket 端点 ─────────────────────────────────────────

@app.websocket("/ws/{session_id}")
async def websocket_endpoint(websocket: WebSocket, session_id: str):
    try:
        await ws_manager.connect(session_id, websocket)
    except Exception as e:
        print(f"WebSocket 连接失败: {e}")
        try:
            await websocket.close(code=4003)
        except Exception:
            pass
        return

    try:
        while True:
            data = await websocket.receive_text()
            # 客户端发来的心跳或其他消息
            if data == "ping":
                await websocket.send_text("pong")
    except Exception as e:
        pass
    finally:
        ws_manager.disconnect(session_id, websocket)


# ─── 健康检查 ───────────────────────────────────────────────

@app.get("/api/health")
async def health_check():
    return {"status": "ok", "service": "AI 科研辅助系统", "model_configured": bool(OPENAI_API_KEY)}


# ─── 会话管理 ───────────────────────────────────────────────

def session_directory(session_id: str) -> Path:
    path = (SESSIONS_DIR / session_id).resolve()
    if path.parent != SESSIONS_DIR.resolve() or path.name != session_id:
        raise HTTPException(400, "无效会话标识")
    return path


@app.post("/api/session/create")
async def create_new_session(request: dict = {}):
    name = (request.get("name") or "").strip() if request else ""
    if name:
        import re
        slug = re.sub(r'[^\w一-鿿]', '_', name)
        slug = re.sub(r'_+', '_', slug).strip('_')[:30]
        if not slug:
            slug = "project"
        session_id = f"{slug}_{uuid.uuid4().hex[:8]}"
    else:
        session_id = str(uuid.uuid4())
    session = await create_session(session_id, name=name)
    return {"session_id": session["id"], "project_name": name, **session}


@app.get("/api/session/{session_id}")
async def get_session_info(session_id: str):
    session = await get_session(session_id)
    if not session:
        return {"error": "会话不存在", "session_id": session_id}
    return session


@app.post("/api/session/{session_id}/advance")
async def advance_stage(session_id: str):
    session = await get_session(session_id)
    if not session:
        return {"error": "会话不存在"}

    next_stage = session["current_stage"] + 1
    if next_stage > 5:
        return {"error": "已到达最后阶段", "current_stage": 5}

    await update_session(session_id, current_stage=next_stage)

    event = create_event(
        "stage_change", next_stage, "workflow",
        f"进入阶段 {next_stage}",
        {"from_stage": session["current_stage"], "to_stage": next_stage},
    )
    await ws_manager.broadcast(session_id, event)

    return {"current_stage": next_stage, "message": f"已进入阶段 {next_stage}"}


# ─── 文件服务（PDF 预览）──────────────────────────────────

@app.get("/api/sessions/{session_id}/files/{kind}/{filename:path}")
async def serve_session_file(session_id: str, kind: str, filename: str, request: Request):
    """提供会话文件的 HTTP 访问（用于 PDF 预览等）。?download=1 触发下载，否则内联预览"""
    if kind not in {"downloaded_papers", "uploaded_papers", "outputs"}:
        raise HTTPException(404, "目录不存在")
    base = session_directory(session_id) / kind
    file_path = (base / filename).resolve()
    if not file_path.is_relative_to(base) or not file_path.is_file():
        raise HTTPException(404, "文件不存在")
    is_download = "download" in request.query_params
    return FileResponse(file_path, filename=file_path.name,
                        media_type="application/pdf",
                        content_disposition_type="attachment" if is_download else "inline")


def _get_dir_size(path: Path) -> int:
    """递归计算目录总大小（字节）"""
    total = 0
    try:
        for entry in os.scandir(path):
            if entry.is_file():
                total += entry.stat().st_size
            elif entry.is_dir():
                total += _get_dir_size(Path(entry.path))
    except Exception:
        pass
    return total


def _format_size(size: int) -> str:
    """字节大小 -> 可读字符串"""
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024:
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


@app.get("/api/sessions/stats")
async def get_sessions_stats():
    """返回所有会话的存储信息，含目录路径和磁盘占用"""
    sessions = await list_sessions()
    total_size = 0
    items = []
    for sess in sessions:
        sid = sess["id"]
        sess_dir = SESSIONS_DIR / sid
        size = _get_dir_size(sess_dir) if sess_dir.exists() else 0
        total_size += size
        uploaded_dir = sess_dir / "uploaded_papers"
        downloaded_dir = sess_dir / "downloaded_papers"
        items.append({
            "session_id": sid,
            "project_name": sess.get("state", {}).get("project_name", ""),
            "created_at": sess["created_at"][:19],
            "current_stage": sess["current_stage"],
            "path": str(sess_dir),
            "size": size,
            "size_fmt": _format_size(size),
            "uploaded_papers": len(list(uploaded_dir.glob("*.pdf"))) if uploaded_dir.exists() else 0,
            "downloaded_papers": len(list(downloaded_dir.glob("*.pdf"))) if downloaded_dir.exists() else 0,
        })
    return {
        "base_path": str(SESSIONS_DIR),
        "total_size": total_size,
        "total_size_fmt": _format_size(total_size),
        "session_count": len(sessions),
        "sessions": items,
    }


@app.post("/api/sessions/cleanup")
async def cleanup_sessions(request: dict = {}):
    """清理会话数据"""
    session_ids = request.get("session_ids", [])
    keep_latest = request.get("keep_latest", 0)

    if session_ids:
        # 删除指定会话
        deleted = []
        for sid in session_ids:
            session_directory(sid)
            await delete_session(sid)
            sess_dir = SESSIONS_DIR / sid
            if sess_dir.exists():
                shutil.rmtree(sess_dir)
            deleted.append(sid)
        return {"deleted": deleted, "message": f"已删除 {len(deleted)} 个会话"}

    if keep_latest and keep_latest > 0:
        sessions = await list_sessions()
        to_delete = sessions[keep_latest:]
        deleted = []
        for sess in to_delete:
            await delete_session(sess["id"])
            sess_dir = SESSIONS_DIR / sess["id"]
            if sess_dir.exists():
                shutil.rmtree(sess_dir)
            deleted.append(sess["id"])
        return {"deleted": deleted, "message": f"保留最近 {keep_latest} 个，已删除 {len(deleted)} 个会话"}

    return {"error": "请提供 session_ids 或 keep_latest 参数"}


@app.post("/api/sessions/{session_id}/open-outputs")
async def open_outputs_folder(session_id: str):
    """打开会话的输出文件夹（资源管理器）"""
    import os
    outputs_dir = session_directory(session_id) / "outputs"
    outputs_dir.mkdir(parents=True, exist_ok=True)
    if os.name == 'nt':
        os.startfile(str(outputs_dir))
    return {"path": str(outputs_dir), "message": "已打开输出文件夹"}


# ─── 注册路由 ────────────────────────────────────────────

from .routers import chat, stage1_search, stage2_analysis, stage3_proposal, stage4_experiment, stage5_writing, agent
app.include_router(chat.router, prefix="/api/chat", tags=["智能对话"])
app.include_router(stage1_search.router, prefix="/api/stage1", tags=["阶段一"])
app.include_router(stage2_analysis.router, prefix="/api/stage2", tags=["阶段二"])
app.include_router(stage3_proposal.router, prefix="/api/stage3", tags=["阶段三"])
app.include_router(stage4_experiment.router, prefix="/api/stage4", tags=["阶段四"])
app.include_router(stage5_writing.router, prefix="/api/stage5", tags=["阶段五"])
app.include_router(agent.router, prefix="/api/agent", tags=["Agent 编排与工具执行"])

from .routers import projects
from fastapi.staticfiles import StaticFiles

app.include_router(projects.router, tags=["项目管理"])
frontend_dist = Path(__file__).resolve().parents[1] / "frontend" / "dist"
app.mount("/assets", StaticFiles(directory=frontend_dist / "assets", check_dir=False), name="assets")


@app.get("/", include_in_schema=False)
@app.get("/stage/{stage:int}", include_in_schema=False)
async def frontend_page():
    index = frontend_dist / "index.html"
    if not index.is_file():
        raise HTTPException(503, "请在 frontend 目录执行 npm ci 和 npm run build")
    return FileResponse(index, headers={"Cache-Control": "no-cache"})


@app.get("/favicon.svg", include_in_schema=False)
async def favicon():
    return FileResponse(frontend_dist / "favicon.svg")
