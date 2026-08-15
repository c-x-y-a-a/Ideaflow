from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from app.gateway.media_jobs import list_media_jobs, public_media_job
from deerflow.runtime.user_context import get_effective_user_id

router = APIRouter(prefix="/api/media-jobs", tags=["media-jobs"])


@router.get("")
async def list_jobs(thread_id: str | None = Query(default=None)) -> dict:
    user_id = get_effective_user_id()
    return {"jobs": list_media_jobs(user_id, thread_id=thread_id)}


@router.get("/{job_id}")
async def get_job(job_id: str) -> dict:
    user_id = get_effective_user_id()
    job = public_media_job(user_id, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Media job not found")
    return job
