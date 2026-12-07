"""异步任务管理器 —— 创建/轮询/取消/获取结果"""

import asyncio
import uuid
from datetime import datetime
from typing import Any, Callable, Coroutine


class AsyncJobManager:
    """管理长时间运行的异步任务，支持取消"""

    def __init__(self):
        self._jobs: dict[str, dict] = {}
        self._cancel_signals: dict[str, asyncio.Event] = {}

    async def create_job(self, coro_factory: Callable[[], Coroutine]) -> str:
        """创建异步任务，返回 job_id"""
        job_id = str(uuid.uuid4())[:8]
        cancel_event = asyncio.Event()
        self._cancel_signals[job_id] = cancel_event

        self._jobs[job_id] = {
            "status": "pending",
            "result": None,
            "error": None,
            "progress": 0,
            "message": "任务已创建",
            "created_at": datetime.now().isoformat(),
        }

        async def _runner():
            try:
                self._jobs[job_id]["status"] = "running"
                self._jobs[job_id]["message"] = "任务执行中..."
                result = await coro_factory()
                # Check if cancelled during execution
                if cancel_event.is_set():
                    self._jobs[job_id]["status"] = "cancelled"
                    self._jobs[job_id]["message"] = "任务已取消"
                    return
                self._jobs[job_id]["status"] = "completed"
                self._jobs[job_id]["result"] = result
                self._jobs[job_id]["progress"] = 100
                self._jobs[job_id]["message"] = "任务完成"
            except asyncio.CancelledError:
                self._jobs[job_id]["status"] = "cancelled"
                self._jobs[job_id]["message"] = "任务已取消"
            except Exception as e:
                self._jobs[job_id]["status"] = "failed"
                self._jobs[job_id]["error"] = str(e)
                self._jobs[job_id]["message"] = f"任务失败: {e}"
            finally:
                self._cancel_signals.pop(job_id, None)

        asyncio.create_task(_runner())
        return job_id

    def cancel_job(self, job_id: str) -> bool:
        """取消正在运行的任务"""
        if job_id not in self._jobs:
            return False
        job = self._jobs[job_id]
        if job["status"] not in ("pending", "running"):
            return False
        # Signal cancellation
        if job_id in self._cancel_signals:
            self._cancel_signals[job_id].set()
            job["status"] = "cancelled"
            job["message"] = "正在取消..."
            return True
        return False

    def is_cancelled(self, job_id: str) -> bool:
        """Check if a job has been cancelled (for use inside coroutines)."""
        if job_id in self._cancel_signals:
            return self._cancel_signals[job_id].is_set()
        return False

    async def check_cancelled(self, job_id: str):
        """Async check — coroutines should call this periodically."""
        if job_id in self._cancel_signals:
            if self._cancel_signals[job_id].is_set():
                raise asyncio.CancelledError("任务已被用户取消")

    def get_status(self, job_id: str) -> dict:
        """获取任务状态"""
        job = self._jobs.get(job_id)
        if not job:
            return {"status": "not_found", "message": "任务不存在"}
        return {
            "status": job["status"],
            "progress": job["progress"],
            "message": job["message"],
            "created_at": job["created_at"],
        }

    def get_result(self, job_id: str) -> Any:
        """获取任务结果"""
        job = self._jobs.get(job_id)
        if not job:
            return None
        if job["status"] == "failed":
            return {"error": job["error"]}
        if job["status"] == "cancelled":
            return {"error": "任务已取消", "cancelled": True}
        return job["result"]

    def update_progress(self, job_id: str, progress: int, message: str):
        """更新任务进度"""
        if job_id in self._jobs:
            self._jobs[job_id]["progress"] = progress
            self._jobs[job_id]["message"] = message

    def cleanup_old_jobs(self, max_age_seconds: int = 3600):
        """清理过期任务"""
        now = datetime.now()
        to_remove = []
        for job_id, job in self._jobs.items():
            created = datetime.fromisoformat(job["created_at"])
            if (now - created).total_seconds() > max_age_seconds:
                to_remove.append(job_id)
        for job_id in to_remove:
            del self._jobs[job_id]
            self._cancel_signals.pop(job_id, None)


# 全局单例
job_manager = AsyncJobManager()
