"""阶段四：实验 —— 路由端点（含自动纠错）"""

import os
import sys
import subprocess
import asyncio
from pathlib import Path
from fastapi import APIRouter
from pydantic import BaseModel, Field
from fastapi.responses import JSONResponse, PlainTextResponse

from ..config import SESSIONS_DIR
from ..database import get_session, update_session
from ..workflow_state import clear_downstream_state
from ..job_manager import job_manager
from ..services.experiment_service import generate_experiment_plan, fix_experiment_code, generate_experiment_design
from ..websocket.manager import ws_manager
from ..websocket.events import create_event

router = APIRouter()

AUTO_FIX_MAX_RETRIES = 3


def _install_dependencies(code: str) -> tuple[str, str]:
    """Try to extract and install pip dependencies from experiment code comments."""
    import re
    installed = []
    failed = []
    # Look for patterns like: # pip install xxx  or  # 依赖: pip install xxx yyy
    patterns = [
        r'#\s*(?:依赖|requires?|dependencies?)[:\s]*pip\s+install\s+(.+)',
        r'#\s*pip\s+install\s+(.+)',
        r'#\s*!pip\s+install\s+(.+)',
    ]
    packages = set()
    for line in code.split('\n'):
        for pat in patterns:
            m = re.search(pat, line, re.IGNORECASE)
            if m:
                for pkg in m.group(1).split():
                    pkg = pkg.strip().rstrip(',').strip('"').strip("'")
                    if pkg and not pkg.startswith('#'):
                        packages.add(pkg)

    python_exe = sys.executable
    for pkg in packages:
        try:
            r = subprocess.run(
                [python_exe, "-m", "pip", "install", pkg],
                capture_output=True, text=True, timeout=60,
            )
            if r.returncode == 0:
                installed.append(pkg)
            else:
                failed.append(f"{pkg}: {r.stderr[:100]}")
        except Exception as e:
            failed.append(f"{pkg}: {e}")

    return ", ".join(installed) if installed else "", "; ".join(failed) if failed else ""


def _run_code(code_path: str) -> dict:
    """Execute a Python script and return results dict."""
    try:
        result = subprocess.run(
            [sys.executable, code_path],
            capture_output=True, text=True, timeout=300,
            cwd=str(Path(code_path).parent),
            encoding='utf-8', errors='replace',
        )
        return {
            "stdout": result.stdout,
            "stderr": result.stderr,
            "returncode": result.returncode,
            "success": result.returncode == 0,
        }
    except subprocess.TimeoutExpired:
        return {"stdout": "", "stderr": "执行超时（5分钟）", "returncode": -1, "success": False}
    except Exception as e:
        return {"stdout": "", "stderr": str(e), "returncode": -1, "success": False}


async def _run_code_async(code_path: str) -> dict:
    """Run _run_code in a thread to avoid blocking the event loop."""
    return await asyncio.to_thread(_run_code, code_path)


@router.post("/{session_id}/experiment-plan")
async def trigger_experiment_plan(session_id: str):
    session = await get_session(session_id)
    if not session: return JSONResponse({"error": "会话不存在"}, status_code=404)

    state = session.get("state", {})
    if not state.get("research_proposal_approved"):
        return JSONResponse({"error": "请先审批研究方案，再生成实验计划"}, status_code=409)
    proposal = state.get("research_proposal_content", "")
    idea = state.get("selected_experiment", {})

    async def _gen(job_id: str = ""):
        if job_id: await job_manager.check_cancelled(job_id)
        job_manager.update_progress(job_id, 10, "正在生成实验代码...")
        await ws_manager.broadcast(session_id, create_event(
            "progress", 4, "experiment_plan", "正在生成实验代码..."))
        plan = await generate_experiment_plan(proposal, idea, session_id=session_id)

        if job_id: await job_manager.check_cancelled(job_id)
        job_manager.update_progress(job_id, 80, "正在保存实验代码...")

        code_dir = Path(SESSIONS_DIR) / session_id / "outputs" / "stage4"
        code_dir.mkdir(parents=True, exist_ok=True)
        code_path = code_dir / "experiment.py"
        code_path.write_text(plan.get("code", ""), encoding="utf-8")

        s = await get_session(session_id)
        st = s.get("state", {})
        st["experiment_plan"] = plan
        st["experiment_code_path"] = str(code_path)
        st["experiment_plan_approved"] = False
        st.pop("experiment_results", None)
        st.pop("experiment_design_content", None)
        st.pop("experiment_design_path", None)
        clear_downstream_state(st, 5)
        await update_session(session_id, state=st)

        await ws_manager.broadcast(session_id, create_event(
            "text", 4, "experiment_plan", f"实验代码已保存到 {code_path}"))
        return plan

    job_id = await job_manager.create_job(lambda: _gen(job_id))
    return {"job_id": job_id}


@router.get("/{session_id}/experiment-plan/{job_id}/status")
async def plan_status(session_id: str, job_id: str): return job_manager.get_status(job_id)

@router.post("/{session_id}/experiment-plan/{job_id}/cancel")
async def cancel_plan(session_id: str, job_id: str):
    success = job_manager.cancel_job(job_id)
    return {"success": success, "message": "已请求取消" if success else "任务不存在或已完成"}

@router.get("/{session_id}/experiment-plan/{job_id}/result")
async def plan_result(session_id: str, job_id: str):
    r = job_manager.get_result(job_id)
    if r is None: return JSONResponse({"error": "未完成"}, status_code=404)
    return r


@router.get("/{session_id}/experiment-plan/approval")
async def plan_approval_status(session_id: str):
    session = await get_session(session_id)
    if not session: return JSONResponse({"error": "会话不存在"}, status_code=404)
    return {"approved": bool(session.get("state", {}).get("experiment_plan_approved"))}


@router.post("/{session_id}/experiment-plan/approval")
async def approve_experiment_plan(session_id: str):
    session = await get_session(session_id)
    if not session: return JSONResponse({"error": "会话不存在"}, status_code=404)
    state = session.get("state", {})
    if not (state.get("experiment_plan") or {}).get("code"):
        return JSONResponse({"error": "请先生成实验代码"}, status_code=400)
    state["experiment_plan_approved"] = True
    await update_session(session_id, state=state)
    return {"approved": True}


class ManualResult(BaseModel):
    output: str = Field(min_length=1, max_length=100000)


@router.post("/{session_id}/manual-result")
async def manual_result(session_id: str, request: ManualResult):
    session = await get_session(session_id)
    if not session:
        return JSONResponse({"error": "会话不存在"}, status_code=404)
    state = session["state"]
    if not state.get("experiment_plan_approved") or not state.get("experiment_plan"):
        return JSONResponse({"error": "请先审批实验代码"}, status_code=409)
    output = request.output.strip()
    if not output:
        return JSONResponse({"error": "请填写实验结果"}, status_code=400)
    result = {"stdout": output, "stderr": "", "success": True, "mode": "manual"}
    if state.get("experiment_results") != result:
        clear_downstream_state(state, 5)
        state["experiment_results"] = result
        status = {**session["stage_status"], "4": "completed", "5": "pending"}
        await update_session(session_id, state=state, stage_status=status, current_stage=5)
    return result


@router.post("/{session_id}/run-experiment")
async def run_experiment(session_id: str, request: dict = {}):
    """运行实验代码，失败时自动调用 LLM 纠错并重试（最多 3 次）"""
    session = await get_session(session_id)
    if not session: return JSONResponse({"error": "会话不存在"}, status_code=404)

    state = session.get("state", {})
    if not state.get("experiment_plan_approved"):
        return JSONResponse({"error": "请先审批实验代码，再启动实验"}, status_code=409)
    code_path = state.get("experiment_code_path", "")

    if not code_path or not os.path.exists(code_path):
        return JSONResponse({"error": "实验代码不存在，请先生成实验计划"}, status_code=400)

    mode = request.get("mode", "auto")
    auto_fix = request.get("auto_fix", True)

    if mode == "manual":
        return {
            "mode": "manual",
            "code_path": code_path,
            "command": f"python {code_path}",
            "message": "请在 VSCode 终端中运行上述命令，完成后上传结果文件"
        }

    if os.getenv("ALLOW_LOCAL_EXPERIMENTS", "").lower() != "true":
        return JSONResponse({"error": "本机执行未启用。审阅代码后可在隔离环境中配置 ALLOW_LOCAL_EXPERIMENTS=true。"}, status_code=403)

    async def _run_with_auto_fix(job_id: str):
        code_path_obj = Path(code_path)
        original_code = code_path_obj.read_text(encoding="utf-8")

        # Step 0: Pre-install dependencies (in thread to avoid blocking)
        job_manager.update_progress(job_id, 5, "检查并安装依赖库...")
        await ws_manager.broadcast(session_id, create_event(
            "progress", 4, "run_experiment", "检查并安装依赖库..."))
        dep_ok, dep_err = await asyncio.to_thread(_install_dependencies, original_code)
        if dep_ok:
            await ws_manager.broadcast(session_id, create_event(
                "progress", 4, "run_experiment", f"已安装依赖: {dep_ok}"))
        if dep_err:
            await ws_manager.broadcast(session_id, create_event(
                "progress", 4, "run_experiment", f"依赖安装警告: {dep_err}"))

        # Check cancellation before starting
        await job_manager.check_cancelled(job_id)

        attempts = []
        current_code = original_code

        for attempt in range(1, AUTO_FIX_MAX_RETRIES + 2):  # 1 initial + 3 fixes
            # Check cancellation before each attempt
            await job_manager.check_cancelled(job_id)

            pct = 10 + (attempt - 1) * 25  # Progress percentage
            if attempt == 1:
                job_manager.update_progress(job_id, pct, f"第 1 次运行实验代码...")
                await ws_manager.broadcast(session_id, create_event(
                    "progress", 4, "run_experiment",
                    f"第 1 次运行实验代码...",
                    {"progress": pct, "attempt": attempt}))
            else:
                job_manager.update_progress(job_id, pct, f"第 {attempt} 次运行（已自动修复 {attempt - 1} 次）...")
                await ws_manager.broadcast(session_id, create_event(
                    "progress", 4, "run_experiment",
                    f"第 {attempt} 次运行（已自动修复 {attempt - 1} 次）...",
                    {"progress": pct, "attempt": attempt, "retries": attempt - 1}))

            result = await _run_code_async(str(code_path_obj))
            result["attempt"] = attempt

            # Check cancellation after run
            await job_manager.check_cancelled(job_id)

            if result["success"]:
                attempts.append(result)
                job_manager.update_progress(job_id, 95, f"实验成功！(第 {attempt} 次运行)")
                await ws_manager.broadcast(session_id, create_event(
                    "stage_change", 4, "run_experiment",
                    f"实验成功！(第 {attempt} 次运行)",
                    {"attempt": attempt, "retries": attempt - 1, "progress": 95}))
                break

            # Record failed attempt
            attempts.append(result)

            # Auto-fix if enabled and retries remain
            if auto_fix and attempt <= AUTO_FIX_MAX_RETRIES:
                job_manager.update_progress(job_id, pct + 5, f"LLM 自动修复中（第 {attempt} 次）...")
                await ws_manager.broadcast(session_id, create_event(
                    "decision", 4, "auto_fix",
                    f"实验失败（exit code: {result['returncode']}），正在通过 LLM 自动修复（第 {attempt} 次）...",
                    {"attempt": attempt, "error_snippet": result["stderr"][:200]}))

                try:
                    fixed = await fix_experiment_code(
                        original_code=current_code,
                        stderr=result["stderr"],
                        stdout=result["stdout"],
                        attempt=attempt,
                        session_id=session_id,
                    )
                    current_code = fixed.get("code", current_code)
                    changes = fixed.get("changes", "")
                    code_path_obj.write_text(current_code, encoding="utf-8")

                    # Try installing new dependencies from fixed code
                    await asyncio.to_thread(_install_dependencies, current_code)

                    await ws_manager.broadcast(session_id, create_event(
                        "progress", 4, "auto_fix",
                        f"LLM 修复完成: {changes}",
                        {"attempt": attempt, "changes": changes}))
                except Exception as e:
                    await ws_manager.broadcast(session_id, create_event(
                        "progress", 4, "auto_fix",
                        f"自动修复调用失败: {e}，将在 {attempt + 1} 秒后重试"))
                    await asyncio.sleep(attempt + 1)
            else:
                break

        # Check cancellation before saving
        await job_manager.check_cancelled(job_id)

        # Build final result
        last = attempts[-1]
        final_result = {
            "stdout": last.get("stdout", ""),
            "stderr": last.get("stderr", ""),
            "returncode": last.get("returncode", -1),
            "success": last.get("success", False),
            "attempts": attempts,
            "total_attempts": len(attempts),
            "auto_fixed": any(a.get("attempt", 1) > 1 for a in attempts),
        }

        # Save state
        s = await get_session(session_id)
        st = s.get("state", {})
        clear_downstream_state(st, 5)
        st["experiment_results"] = final_result
        st["experiment_code_path"] = str(code_path_obj)
        stage_status = s.get("stage_status", {})
        stage_status["4"] = "completed" if final_result["success"] else "in_progress"
        await update_session(session_id, state=st, stage_status=stage_status)

        if final_result["success"]:
            await ws_manager.broadcast(session_id, create_event(
                "stage_change", 4, "run_experiment",
                f"实验成功（共 {len(attempts)} 次运行{', 自动修复' if final_result.get('auto_fixed') else ''}）",
                {"success": True, "total_attempts": len(attempts),
                 "auto_fixed": final_result.get("auto_fixed", False)}))
        else:
            await ws_manager.broadcast(session_id, create_event(
                "stage_change", 4, "run_experiment",
                f"实验最终未成功（共 {len(attempts)} 次运行）",
                {"success": False, "total_attempts": len(attempts)}))

        return final_result

    job_id = await job_manager.create_job(lambda: _run_with_auto_fix(job_id))
    return {"job_id": job_id, "mode": "auto", "auto_fix": auto_fix,
            "max_retries": AUTO_FIX_MAX_RETRIES}


@router.post("/{session_id}/run-experiment/{job_id}/cancel")
async def cancel_run(session_id: str, job_id: str):
    success = job_manager.cancel_job(job_id)
    return {"success": success, "message": "已请求取消" if success else "任务不存在或已完成"}

@router.get("/{session_id}/run-experiment/{job_id}/status")
async def run_status(session_id: str, job_id: str): return job_manager.get_status(job_id)

@router.get("/{session_id}/run-experiment/{job_id}/result")
async def run_result(session_id: str, job_id: str):
    r = job_manager.get_result(job_id)
    if r is None: return JSONResponse({"error": "未完成"}, status_code=404)
    return r


# ── 实验设计文档 ──

@router.post("/{session_id}/experiment-design")
async def trigger_experiment_design(session_id: str):
    session = await get_session(session_id)
    if not session: return JSONResponse({"error": "会话不存在"}, status_code=404)

    state = session.get("state", {})
    proposal = state.get("research_proposal_content", "")
    idea = state.get("selected_experiment", {})
    plan = state.get("experiment_plan")

    async def _gen(job_id: str = ""):
        if job_id: await job_manager.check_cancelled(job_id)
        job_manager.update_progress(job_id, 10, "正在生成实验设计文档...")
        await ws_manager.broadcast(session_id, create_event(
            "progress", 4, "experiment_design", "正在生成实验设计文档..."))
        design = await generate_experiment_design(
            proposal, idea, experiment_plan=plan, session_id=session_id)

        if job_id: await job_manager.check_cancelled(job_id)
        job_manager.update_progress(job_id, 90, "正在保存实验设计文档...")

        s = await get_session(session_id)
        st = s.get("state", {})
        st["experiment_design_content"] = design.get("content", "")
        st["experiment_design_path"] = design.get("path", "")
        await update_session(session_id, state=st)

        await ws_manager.broadcast(session_id, create_event(
            "text", 4, "experiment_design", "实验设计文档已生成并保存"))
        return design

    job_id = await job_manager.create_job(lambda: _gen(job_id))
    return {"job_id": job_id}


@router.get("/{session_id}/experiment-design/{job_id}/status")
async def design_status(session_id: str, job_id: str):
    return job_manager.get_status(job_id)


@router.post("/{session_id}/experiment-design/{job_id}/cancel")
async def cancel_design(session_id: str, job_id: str):
    success = job_manager.cancel_job(job_id)
    return {"success": success, "message": "已请求取消" if success else "任务不存在或已完成"}


@router.get("/{session_id}/experiment-design/{job_id}/result")
async def design_result(session_id: str, job_id: str):
    r = job_manager.get_result(job_id)
    if r is None: return JSONResponse({"error": "未完成"}, status_code=404)
    return r


@router.get("/{session_id}/experiment-design/download")
async def download_design(session_id: str):
    session = await get_session(session_id)
    if not session:
        return JSONResponse({"error": "会话不存在"}, status_code=404)
    state = session.get("state", {})
    content = state.get("experiment_design_content", "")
    if not content:
        return JSONResponse({"error": "尚未生成实验设计文档"}, status_code=400)
    return PlainTextResponse(content, media_type="text/markdown",
                             headers={"Content-Disposition": "attachment; filename=experiment_design.md"})
