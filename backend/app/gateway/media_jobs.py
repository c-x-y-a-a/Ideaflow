from __future__ import annotations

import json
import threading
import time
import traceback
import uuid
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from deerflow.config.paths import get_paths, make_safe_user_id

MediaJobStatus = Literal["queued", "running", "succeeded", "failed"]
MediaJobKind = Literal["video_generation", "video_edit", "video_first_frame"]
_RETURN_REFRESH_DELAY_SECONDS = 1.0

_store_lock = threading.RLock()


def utc_now_iso_z() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _jobs_path(user_id: str) -> Path:
    safe_user_id = make_safe_user_id(user_id)
    return get_paths().user_dir(safe_user_id) / "media-jobs" / "jobs.json"


def _load_jobs(user_id: str) -> dict[str, dict[str, Any]]:
    path = _jobs_path(user_id)
    with _store_lock:
        if not path.exists():
            return {}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        if not isinstance(data, dict):
            return {}
        jobs = data.get("jobs", data)
        if not isinstance(jobs, dict):
            return {}
        return {str(key): value for key, value in jobs.items() if isinstance(value, dict)}


def _save_jobs(user_id: str, jobs: dict[str, dict[str, Any]]) -> None:
    path = _jobs_path(user_id)
    with _store_lock:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".{uuid.uuid4().hex}.tmp")
        tmp.write_text(json.dumps({"jobs": jobs}, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)


def get_media_job(user_id: str, job_id: str) -> dict[str, Any] | None:
    return deepcopy(_load_jobs(user_id).get(job_id))


def list_media_jobs(user_id: str, *, thread_id: str | None = None) -> list[dict[str, Any]]:
    jobs = list(_load_jobs(user_id).values())
    if thread_id:
        jobs = [job for job in jobs if job.get("thread_id") == thread_id]
    jobs.sort(key=lambda job: str(job.get("created_at", "")), reverse=True)
    return [_public_job(job) for job in jobs]


def update_media_job(user_id: str, job_id: str, patch: dict[str, Any]) -> dict[str, Any] | None:
    jobs = _load_jobs(user_id)
    job = jobs.get(job_id)
    if job is None:
        return None
    next_job = {**job, **patch, "updated_at": utc_now_iso_z()}
    jobs[job_id] = next_job
    _save_jobs(user_id, jobs)
    return deepcopy(next_job)


def submit_video_generation_job(
    *,
    user_id: str,
    thread_id: str | None,
    outputs_path: str,
    prompt: str,
    final_prompt: str,
    aspect_ratio: str,
    duration_seconds: int,
    config: dict[str, Any],
) -> dict[str, Any]:
    worker_payload = {
        "outputs_path": outputs_path,
        "final_prompt": final_prompt,
        "duration_seconds": duration_seconds,
        "aspect_ratio": aspect_ratio,
        "config": config,
    }
    job = _create_job(
        user_id=user_id,
        thread_id=thread_id,
        kind="video_generation",
        title="视频生成任务",
        parameters={
            "prompt": prompt,
            "aspect_ratio": aspect_ratio,
            "duration_seconds": duration_seconds,
            "model": config.get("model", ""),
            "quality": config.get("quality", ""),
        },
    )
    _start_worker(_run_video_generation_job, user_id, job["id"], worker_payload)
    return _latest_public_job_after_brief_delay(user_id, job)


def submit_video_edit_job(
    *,
    user_id: str,
    thread_id: str | None,
    outputs_path: str,
    prompt: str,
    negative_prompt: str | None,
    video_url: str,
    reference_image_urls: list[str],
    resolution: str,
    ratio: str | None,
    duration_seconds: int | None,
    audio_setting: bool,
    prompt_extend: bool,
    watermark: bool,
    seed: int | None,
    config: dict[str, Any],
) -> dict[str, Any]:
    worker_payload = {
        "outputs_path": outputs_path,
        "prompt": prompt,
        "negative_prompt": negative_prompt,
        "video_url": video_url,
        "reference_image_urls": reference_image_urls,
        "resolution": resolution,
        "ratio": ratio,
        "duration_seconds": duration_seconds,
        "audio_setting": audio_setting,
        "prompt_extend": prompt_extend,
        "watermark": watermark,
        "seed": seed,
        "config": config,
    }
    job = _create_job(
        user_id=user_id,
        thread_id=thread_id,
        kind="video_edit",
        title="视频编辑任务",
        parameters={
            "prompt": prompt,
            "negative_prompt": negative_prompt or "",
            "source_video_url": video_url,
            "reference_image_count": len(reference_image_urls),
            "resolution": resolution,
            "ratio": ratio or "",
            "duration_seconds": duration_seconds,
            "audio_setting": audio_setting,
            "prompt_extend": bool(prompt_extend),
            "watermark": bool(watermark),
            "seed": seed,
            "model": config.get("model", ""),
        },
    )
    _start_worker(_run_video_edit_job, user_id, job["id"], worker_payload)
    return _latest_public_job_after_brief_delay(user_id, job)


def submit_video_first_frame_job(
    *,
    user_id: str,
    thread_id: str | None,
    outputs_path: str,
    prompt: str,
    first_frame_image: str,
    first_frame_url: str,
    negative_prompt: str | None,
    resolution: str,
    ratio: str | None,
    duration_seconds: int,
    prompt_extend: bool,
    watermark: bool,
    seed: int | None,
    config: dict[str, Any],
    provider_action: str = "image-to-video",
    job_title: str = "First-frame video generation",
    image_parameter_name: str = "first_frame_image",
) -> dict[str, Any]:
    worker_payload = {
        "outputs_path": outputs_path,
        "prompt": prompt,
        "first_frame_url": first_frame_url,
        "negative_prompt": negative_prompt,
        "resolution": resolution,
        "ratio": ratio,
        "duration_seconds": duration_seconds,
        "prompt_extend": prompt_extend,
        "watermark": watermark,
        "seed": seed,
        "config": config,
        "provider_action": provider_action,
    }
    image_parameters = {"reference_image": first_frame_image} if image_parameter_name == "reference_image" else {"first_frame_image": first_frame_image}
    job = _create_job(
        user_id=user_id,
        thread_id=thread_id,
        kind="video_first_frame",
        title=job_title,
        parameters={
            "prompt": prompt,
            **image_parameters,
            "negative_prompt": negative_prompt or "",
            "resolution": resolution,
            "ratio": ratio or "",
            "duration_seconds": duration_seconds,
            "prompt_extend": bool(prompt_extend),
            "watermark": bool(watermark),
            "seed": seed,
            "model": config.get("model", ""),
        },
    )
    _start_worker(_run_video_first_frame_job, user_id, job["id"], worker_payload)
    return _latest_public_job_after_brief_delay(user_id, job)


def _create_job(
    *,
    user_id: str,
    thread_id: str | None,
    kind: MediaJobKind,
    title: str,
    parameters: dict[str, Any],
) -> dict[str, Any]:
    now = utc_now_iso_z()
    job_id = f"media-job-{uuid.uuid4().hex[:12]}"
    job = {
        "id": job_id,
        "user_id": user_id,
        "thread_id": thread_id or "",
        "kind": kind,
        "title": title,
        "status": "queued",
        "progress_label": "已提交，等待开始",
        "parameters": parameters,
        "artifacts": [],
        "provider_task": {},
        "error": "",
        "created_at": now,
        "updated_at": now,
        "started_at": "",
        "completed_at": "",
    }
    jobs = _load_jobs(user_id)
    jobs[job_id] = job
    _save_jobs(user_id, jobs)
    return _public_job(job)


def _start_worker(target, user_id: str, job_id: str, worker_payload: dict[str, Any]) -> None:
    thread = threading.Thread(target=target, args=(user_id, job_id, worker_payload), daemon=True)
    thread.start()


def _latest_public_job_after_brief_delay(user_id: str, job: dict[str, Any]) -> dict[str, Any]:
    """Return a freshly-read job so immediate config/quota failures reach the LLM."""
    time.sleep(_RETURN_REFRESH_DELAY_SECONDS)
    return public_media_job(user_id, str(job.get("id") or "")) or job


def _run_video_generation_job(user_id: str, job_id: str, payload: dict[str, Any]) -> None:
    update_media_job(
        user_id,
        job_id,
        {
            "status": "running",
            "progress_label": "正在调用视频生成模型",
            "started_at": utc_now_iso_z(),
        },
    )
    started = time.monotonic()
    try:
        from deerflow.tools.builtins.generate_video_tool import (
            _call_video_generation_api,
            _save_generated_video,
        )

        video_items, task_result = _call_video_generation_api(
            prompt=payload["final_prompt"],
            duration_seconds=int(payload["duration_seconds"]),
            aspect_ratio=payload["aspect_ratio"],
            config=payload["config"],
        )
        update_media_job(user_id, job_id, {"progress_label": "模型已完成，正在保存视频"})
        artifacts = [_save_generated_video(Path(payload["outputs_path"]), item, index, payload["config"].get("api_key", "")) for index, item in enumerate(video_items[:1])]
        usage = task_result.get("usage") if isinstance(task_result, dict) else None
        update_media_job(
            user_id,
            job_id,
            {
                "status": "succeeded",
                "progress_label": "视频已生成完成",
                "artifacts": artifacts,
                "provider_task": _provider_summary(task_result),
                "usage": usage or {},
                "completed_at": utc_now_iso_z(),
                "duration_ms": int((time.monotonic() - started) * 1000),
            },
        )
    except Exception as exc:
        _mark_job_failed(user_id, job_id, exc)


def _run_video_first_frame_job(user_id: str, job_id: str, payload: dict[str, Any]) -> None:
    update_media_job(
        user_id,
        job_id,
        {
            "status": "running",
            "progress_label": "Submitting first-frame video task",
            "started_at": utc_now_iso_z(),
        },
    )
    started = time.monotonic()
    try:
        from deerflow.tools.builtins.generate_video_from_first_frame_tool import _call_video_first_frame_api
        from deerflow.tools.builtins.generate_video_tool import _save_generated_video

        video_items, task_result = _call_video_first_frame_api(
            prompt=payload["prompt"],
            first_frame_url=payload["first_frame_url"],
            negative_prompt=payload.get("negative_prompt"),
            resolution=payload["resolution"],
            ratio=payload.get("ratio"),
            duration_seconds=int(payload["duration_seconds"]),
            prompt_extend=bool(payload.get("prompt_extend", True)),
            watermark=bool(payload.get("watermark", False)),
            seed=payload.get("seed"),
            config=payload["config"],
            provider_action=str(payload.get("provider_action") or "image-to-video"),
        )
        update_media_job(user_id, job_id, {"progress_label": "Model finished, saving video"})
        artifacts = [_save_generated_video(Path(payload["outputs_path"]), item, index, payload["config"].get("api_key", "")) for index, item in enumerate(video_items[:1])]
        usage = task_result.get("usage") if isinstance(task_result, dict) else None
        update_media_job(
            user_id,
            job_id,
            {
                "status": "succeeded",
                "progress_label": "First-frame video generated",
                "artifacts": artifacts,
                "provider_task": _provider_summary(task_result),
                "usage": usage or {},
                "completed_at": utc_now_iso_z(),
                "duration_ms": int((time.monotonic() - started) * 1000),
            },
        )
    except Exception as exc:
        _mark_job_failed(user_id, job_id, exc)


def _run_video_edit_job(user_id: str, job_id: str, payload: dict[str, Any]) -> None:
    update_media_job(
        user_id,
        job_id,
        {
            "status": "running",
            "progress_label": "正在提交视频编辑任务",
            "started_at": utc_now_iso_z(),
        },
    )
    started = time.monotonic()
    try:
        from deerflow.tools.builtins.edit_video_tool import _call_video_edit_api
        from deerflow.tools.builtins.generate_video_tool import _save_generated_video

        video_items, task_result = _call_video_edit_api(
            prompt=payload["prompt"],
            negative_prompt=payload.get("negative_prompt"),
            video_url=payload["video_url"],
            reference_image_urls=payload.get("reference_image_urls") or [],
            resolution=payload["resolution"],
            ratio=payload.get("ratio"),
            duration_seconds=payload.get("duration_seconds"),
            audio_setting=payload["audio_setting"],
            prompt_extend=bool(payload.get("prompt_extend", True)),
            watermark=bool(payload.get("watermark", False)),
            seed=payload.get("seed"),
            config=payload["config"],
        )
        update_media_job(user_id, job_id, {"progress_label": "模型已完成，正在保存视频"})
        artifacts = [_save_generated_video(Path(payload["outputs_path"]), item, index, payload["config"].get("api_key", "")) for index, item in enumerate(video_items[:1])]
        usage = task_result.get("usage") if isinstance(task_result, dict) else None
        update_media_job(
            user_id,
            job_id,
            {
                "status": "succeeded",
                "progress_label": "视频编辑完成",
                "artifacts": artifacts,
                "provider_task": _provider_summary(task_result),
                "usage": usage or {},
                "completed_at": utc_now_iso_z(),
                "duration_ms": int((time.monotonic() - started) * 1000),
            },
        )
    except Exception as exc:
        _mark_job_failed(user_id, job_id, exc)


def _mark_job_failed(user_id: str, job_id: str, exc: Exception) -> None:
    update_media_job(
        user_id,
        job_id,
        {
            "status": "failed",
            "progress_label": "任务失败",
            "error": f"{type(exc).__name__}: {exc}",
            "traceback": traceback.format_exc()[-4000:],
            "completed_at": utc_now_iso_z(),
        },
    )


def _provider_summary(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    output = value.get("output")
    if isinstance(output, dict):
        return {
            "task_id": output.get("task_id") or value.get("task_id") or value.get("id") or "",
            "task_status": output.get("task_status") or output.get("status") or value.get("status") or "",
        }
    return {
        "task_id": value.get("task_id") or value.get("id") or "",
        "status": value.get("status") or "",
    }


def _public_job(job: dict[str, Any]) -> dict[str, Any]:
    public = deepcopy(job)
    public.pop("worker_payload", None)
    public.pop("traceback", None)
    public.pop("user_id", None)
    return public


def public_media_job(user_id: str, job_id: str) -> dict[str, Any] | None:
    job = _load_jobs(user_id).get(job_id)
    return _public_job(job) if job is not None else None
