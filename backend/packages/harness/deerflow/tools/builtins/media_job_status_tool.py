from __future__ import annotations

import json
from typing import Any

from langchain.tools import tool
from langgraph.config import get_config

from deerflow.runtime.user_context import get_effective_user_id
from deerflow.tools.types import Runtime


def _get_thread_id(runtime: Runtime) -> str | None:
    thread_id = runtime.context.get("thread_id") if runtime.context else None
    if thread_id:
        return str(thread_id)

    runtime_config = getattr(runtime, "config", None) or {}
    thread_id = runtime_config.get("configurable", {}).get("thread_id")
    if thread_id:
        return str(thread_id)

    try:
        thread_id = get_config().get("configurable", {}).get("thread_id")
        return str(thread_id) if thread_id else None
    except RuntimeError:
        return None


def _public_job_summary(job: dict[str, Any]) -> dict[str, Any]:
    parameters = job.get("parameters") if isinstance(job.get("parameters"), dict) else {}
    return {
        "id": str(job.get("id") or ""),
        "thread_id": str(job.get("thread_id") or ""),
        "kind": str(job.get("kind") or ""),
        "title": str(job.get("title") or ""),
        "status": str(job.get("status") or ""),
        "progress_label": str(job.get("progress_label") or ""),
        "error": str(job.get("error") or ""),
        "artifacts": [item for item in job.get("artifacts") or [] if isinstance(item, str)],
        "parameters": {
            "model": parameters.get("model") or "",
            "ratio": parameters.get("ratio") or parameters.get("aspect_ratio") or "",
            "resolution": parameters.get("resolution") or parameters.get("quality") or "",
            "duration_seconds": parameters.get("duration_seconds"),
            "prompt": parameters.get("prompt") or "",
        },
        "provider_task": job.get("provider_task") if isinstance(job.get("provider_task"), dict) else {},
        "created_at": str(job.get("created_at") or ""),
        "updated_at": str(job.get("updated_at") or ""),
        "completed_at": str(job.get("completed_at") or ""),
        "duration_ms": job.get("duration_ms"),
    }


@tool("check_media_job_status", parse_docstring=True)
def check_media_job_status_tool(
    runtime: Runtime,
    job_id: str | None = None,
    include_completed: bool = True,
    limit: int = 5,
) -> str:
    """Check the latest status of async media generation jobs.

    Use this tool whenever the user asks about a video/image generation task,
    the chat card status, whether a media job finished, why a media job failed,
    or what generated artifacts are available. The original generation tool
    only confirms that a background job was submitted; this tool reads the
    current backend job state. If a job status is "failed", tell the user it
    failed and include the error. Do not claim that the job is still normal
    merely because an earlier tool result said it was queued or submitted.

    Args:
        job_id: Optional exact media job id. If omitted, returns recent media jobs for the current thread.
        include_completed: Whether to include succeeded and failed jobs when listing recent jobs.
        limit: Maximum number of recent jobs to return, between 1 and 20.
    """
    user_id = get_effective_user_id()
    thread_id = _get_thread_id(runtime)
    limit = min(max(int(limit or 5), 1), 20)

    from app.gateway.media_jobs import list_media_jobs, public_media_job

    if job_id and job_id.strip():
        job = public_media_job(user_id, job_id.strip())
        jobs = [_public_job_summary(job)] if job else []
    else:
        raw_jobs = list_media_jobs(user_id, thread_id=thread_id)
        if not include_completed:
            raw_jobs = [
                job
                for job in raw_jobs
                if str(job.get("status") or "") in {"queued", "running"}
            ]
        jobs = [_public_job_summary(job) for job in raw_jobs[:limit]]

    failed = [job for job in jobs if job["status"] == "failed"]
    running = [job for job in jobs if job["status"] in {"queued", "running"}]
    succeeded = [job for job in jobs if job["status"] == "succeeded"]

    payload = {
        "type": "media_job_status",
        "thread_id": thread_id or "",
        "job_id": job_id or "",
        "jobs": jobs,
        "summary": {
            "total_returned": len(jobs),
            "failed": len(failed),
            "running_or_queued": len(running),
            "succeeded": len(succeeded),
        },
        "answer_instructions": (
            "Use these current backend statuses as authoritative for media jobs. "
            "If any relevant job is failed, clearly say it failed and include the error. "
            "If artifacts are present, show or reference them."
        ),
    }
    return json.dumps(payload, ensure_ascii=False)
