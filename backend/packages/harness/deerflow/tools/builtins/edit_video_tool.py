from __future__ import annotations

import json
import mimetypes
import os
import re
from pathlib import Path
from typing import Annotated, Any

import httpx
from langchain.tools import InjectedToolCallId, tool
from langchain_core.messages import ToolMessage
from langgraph.types import Command

from deerflow.agents.human_input import read_human_input_response
from deerflow.config.paths import VIRTUAL_PATH_PREFIX, get_paths
from deerflow.runtime.user_context import get_effective_user_id, resolve_runtime_user_id
from deerflow.tools.builtins.generate_video_tool import (
    VideoGenerationConfigError,
    _extract_http_error_detail,
    _extract_video_items,
    _get_outputs_path,
    _get_thread_id,
    _load_video_generation_config,
    _message_text,
    _poll_video_generation_task,
    _resolve_video_endpoint,
)
from deerflow.tools.types import Runtime

_WAN26_FLASH_VIDEO_EDIT_MODEL = "wan2.6-flash"
_MAX_VIDEO_UPLOAD_BYTES = 50 * 1024 * 1024
_VALID_RESOLUTIONS = {"720p", "1080p"}
_VALID_DURATIONS = {5, 10, 15}
_TOAPIS_UPLOAD_VIDEO_MIME_TYPES = {"video/mp4", "video/webm", "video/quicktime"}
_CONFIRM_TEXTS = (
    "\u786e\u8ba4\u751f\u6210",
    "\u786e\u8ba4",
    "\u540c\u610f",
    "\u5f00\u59cb\u751f\u6210",
    "\u751f\u6210\u5427",
    "yes",
    "confirm",
    "approved",
)


def _load_video_edit_config() -> dict[str, Any]:
    base = _load_video_generation_config()
    stored_edit_config: dict[str, Any] = {}
    try:
        from app.gateway.integrations_config import get_integrations_config_store
        from deerflow.runtime.user_context import get_effective_user_id

        user_id = get_effective_user_id()
        stored = get_integrations_config_store().load(user_id)
        section = stored.get("video_generation")
        if isinstance(section, dict):
            stored_edit_config = section
    except Exception:
        stored_edit_config = {}

    return {
        **base,
        "enabled": bool(base.get("enabled")) or os.getenv("VIDEO_EDIT_ENABLED", "").lower() in {"1", "true", "yes", "on"},
        "base_url": (os.getenv("VIDEO_EDIT_BASE_URL") or base.get("base_url") or "").strip(),
        "api_key": (os.getenv("VIDEO_EDIT_API_KEY") or base.get("api_key") or "").strip(),
        "model": (os.getenv("VIDEO_EDIT_MODEL") or stored_edit_config.get("edit_model") or _WAN26_FLASH_VIDEO_EDIT_MODEL).strip(),
        "quality": (os.getenv("VIDEO_EDIT_RESOLUTION") or stored_edit_config.get("edit_resolution") or "1080p").strip(),
        "default_duration": os.getenv("VIDEO_EDIT_DEFAULT_DURATION") or stored_edit_config.get("edit_duration") or 5,
        "audio": os.getenv("VIDEO_EDIT_AUDIO") or stored_edit_config.get("edit_audio", True),
        "watermark": os.getenv("VIDEO_EDIT_WATERMARK") or stored_edit_config.get("edit_watermark", False),
    }


def _has_recent_video_edit_confirmation(runtime: Runtime) -> bool:
    messages = (runtime.state or {}).get("messages") or []
    for message in list(messages)[-16:]:
        additional_kwargs = getattr(message, "additional_kwargs", None)
        response = read_human_input_response(additional_kwargs)
        if response:
            value = response.get("value", "").strip().lower()
            if any(text.lower() in value for text in _CONFIRM_TEXTS):
                return True
        if getattr(message, "type", None) == "human":
            text = _message_text(message).strip().lower()
            if any(confirm.lower() in text for confirm in _CONFIRM_TEXTS):
                return True
    return False


def _resolve_resolution(resolution: str | None, default_resolution: str) -> str:
    value = (resolution or default_resolution or "1080p").strip().lower()
    if value in _VALID_RESOLUTIONS:
        return value
    raise VideoGenerationConfigError('wan2.6-flash video edit resolution must be "720p" or "1080p".')


def _resolve_ratio(ratio: str | None) -> str | None:
    value = (ratio or "").strip()
    if not value:
        return None
    raise VideoGenerationConfigError("wan2.6-flash video edit does not support ratio/aspect_ratio. Omit ratio.")


def _resolve_duration(duration_seconds: int | None, default_duration: object) -> int:
    if duration_seconds is None:
        try:
            value = int(default_duration)
        except (TypeError, ValueError):
            value = 5
    else:
        value = int(duration_seconds)
    if value in _VALID_DURATIONS:
        return value
    raise VideoGenerationConfigError("wan2.6-flash video edit duration_seconds must be one of: 5, 10, 15.")


def _resolve_audio_enabled(audio_setting: str | bool | None, default_audio: object) -> bool:
    value = default_audio if audio_setting is None else audio_setting
    if isinstance(value, bool):
        return value
    normalized = str(value).strip().lower()
    if normalized in {"true", "1", "yes", "on", "enabled"}:
        return True
    if normalized in {"false", "0", "no", "off", "disabled"}:
        return False
    raise VideoGenerationConfigError('wan2.6-flash video edit audio_setting must be "true" or "false".')


def _resolve_watermark(watermark: bool | None, default_watermark: object) -> bool:
    value = default_watermark if watermark is None else watermark
    if isinstance(value, bool):
        return value
    normalized = str(value).strip().lower()
    if normalized in {"true", "1", "yes", "on", "enabled"}:
        return True
    if normalized in {"false", "0", "no", "off", "disabled"}:
        return False
    raise VideoGenerationConfigError('wan2.6-flash video edit watermark must be "true" or "false".')


def _is_public_video_url(value: str) -> bool:
    return value.strip().lower().startswith(("http://", "https://"))


def _resolve_source_video_url(runtime: Runtime, video_ref: str, config: dict[str, Any]) -> str:
    value = (video_ref or "").strip()
    if not value:
        raise VideoGenerationConfigError("video_url is required.")
    if _is_public_video_url(value):
        return value

    actual_path = _resolve_asset_library_video_path(runtime, value) or _resolve_thread_video_path(runtime, value)
    if not actual_path.is_file():
        raise VideoGenerationConfigError(f"Source video file not found: {video_ref}")
    if actual_path.stat().st_size > _MAX_VIDEO_UPLOAD_BYTES:
        raise VideoGenerationConfigError("ToApis video upload supports files up to 50 MB.")

    mime_type = mimetypes.guess_type(actual_path.name)[0] or _detect_video_mime_from_suffix(actual_path)
    if mime_type not in _TOAPIS_UPLOAD_VIDEO_MIME_TYPES:
        raise VideoGenerationConfigError("ToApis video upload supports MP4, WebM, and MOV videos.")

    return _upload_video_file_to_toapis(actual_path, mime_type, config)


def _resolve_thread_video_path(runtime: Runtime, video_path: str) -> Path:
    thread_id = _get_thread_id(runtime)
    if not thread_id:
        raise VideoGenerationConfigError("Thread ID is not available.")

    user_id = resolve_runtime_user_id(runtime)
    thread_data = (runtime.state or {}).get("thread_data") or {}
    allowed_dirs = [
        Path(path).resolve()
        for path in (
            thread_data.get("uploads_path"),
            thread_data.get("workspace_path"),
            thread_data.get("outputs_path"),
        )
        if path
    ]
    if not allowed_dirs:
        raise VideoGenerationConfigError("Thread file directories are not available.")

    stripped = video_path.lstrip("/")
    virtual_prefix = VIRTUAL_PATH_PREFIX.lstrip("/")
    if stripped == virtual_prefix or stripped.startswith(virtual_prefix + "/"):
        actual_path = get_paths().resolve_virtual_path(thread_id, video_path, user_id=user_id)
    else:
        actual_path = Path(video_path).expanduser().resolve()

    resolved = actual_path.resolve()
    for allowed_dir in allowed_dirs:
        try:
            resolved.relative_to(allowed_dir)
            return resolved
        except ValueError:
            continue
    raise VideoGenerationConfigError("Source video must be a public URL, asset-library video id, or a file under /mnt/user-data/uploads, /mnt/user-data/workspace, or /mnt/user-data/outputs.")


def _resolve_asset_library_video_path(runtime: Runtime, video_ref: str) -> Path | None:
    asset_id = _extract_asset_library_id(video_ref)
    if not asset_id:
        return None

    from app.gateway.asset_library.store import get_asset_library_store

    user_id = resolve_runtime_user_id(runtime)
    store = get_asset_library_store()
    asset = store.get_asset(user_id, asset_id)
    if asset is None:
        raise VideoGenerationConfigError(f"Asset-library video not found: {asset_id}")
    if asset.get("asset_type") != "video":
        raise VideoGenerationConfigError(f"Asset-library item is not a video: {asset_id}")

    files_dir = store.files_dir(user_id).resolve()
    stored_filename = str(asset.get("stored_filename") or "")
    path = (files_dir / stored_filename).resolve()
    try:
        path.relative_to(files_dir)
    except ValueError as exc:
        raise VideoGenerationConfigError(f"Invalid asset-library video path: {asset_id}") from exc
    return path


def _extract_asset_library_id(video_ref: str) -> str | None:
    value = video_ref.strip()
    if value.startswith("asset-library:"):
        value = value.split(":", 1)[1].strip()
    if re.fullmatch(r"asset-[A-Za-z0-9_-]+", value):
        return value
    return None


def _detect_video_mime_from_suffix(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".mp4":
        return "video/mp4"
    if suffix == ".webm":
        return "video/webm"
    if suffix == ".mov":
        return "video/quicktime"
    return ""


def _resolve_toapis_video_upload_endpoint(base_url: str) -> str:
    clean = base_url.rstrip("/")
    if not clean:
        raise VideoGenerationConfigError("ToApis base URL is not configured.")
    if clean.endswith("/uploads/videos"):
        return clean
    for suffix in ("/videos/generations", "/images/generations", "/uploads/images"):
        if clean.endswith(suffix):
            return f"{clean[: -len(suffix)]}/uploads/videos"
    if clean.endswith("/v1"):
        return f"{clean}/uploads/videos"
    return f"{clean}/v1/uploads/videos"


def _upload_video_file_to_toapis(path: Path, mime_type: str, config: dict[str, Any]) -> str:
    if not config.get("api_key"):
        raise VideoGenerationConfigError("ToApis video upload requires an API key.")
    if mime_type not in _TOAPIS_UPLOAD_VIDEO_MIME_TYPES:
        raise VideoGenerationConfigError("ToApis video upload supports MP4, WebM, and MOV videos.")

    endpoint = _resolve_toapis_video_upload_endpoint(str(config.get("base_url") or ""))
    headers = {"Authorization": f"Bearer {config['api_key']}"}
    with httpx.Client(timeout=httpx.Timeout(300.0, connect=15.0), follow_redirects=True) as client:
        with path.open("rb") as file_handle:
            response = client.post(endpoint, headers=headers, files={"file": (path.name, file_handle, mime_type)})
        _raise_video_edit_api_error(response)
        url = _extract_toapis_uploaded_video_url(response.json())
    if not url:
        raise VideoGenerationConfigError("ToApis video upload API returned no video URL.")
    return url


def _extract_toapis_uploaded_video_url(response_json: dict[str, Any]) -> str | None:
    for key in ("url", "video_url", "file_url"):
        value = response_json.get(key)
        if isinstance(value, str) and value:
            return value
    data = response_json.get("data")
    if isinstance(data, dict):
        nested = _extract_toapis_uploaded_video_url(data)
        if nested:
            return nested
    result = response_json.get("result")
    if isinstance(result, dict):
        nested = _extract_toapis_uploaded_video_url(result)
        if nested:
            return nested
    return None


def _extract_task_id(response_json: dict[str, Any]) -> str | None:
    task_id = response_json.get("task_id") or response_json.get("id")
    if isinstance(task_id, str) and task_id:
        return task_id
    output = response_json.get("output")
    if isinstance(output, dict):
        task_id = output.get("task_id")
        if isinstance(task_id, str) and task_id:
            return task_id
    return None


def _raise_video_edit_api_error(response: httpx.Response) -> None:
    try:
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        detail = _extract_http_error_detail(response)
        raise VideoGenerationConfigError(f"Video edit API returned HTTP {response.status_code}: {detail}") from exc


def _call_video_edit_api(
    *,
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
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if not config["enabled"]:
        raise VideoGenerationConfigError("Video edit is not enabled in Settings > Config or VIDEO_EDIT_ENABLED.")
    if not config["api_key"]:
        raise VideoGenerationConfigError("Video edit API key is not configured.")
    model = str(config.get("model") or "").strip().lower()
    if model != _WAN26_FLASH_VIDEO_EDIT_MODEL:
        raise VideoGenerationConfigError("Only wan2.6-flash is currently adapted for video edit.")
    if not _is_public_video_url(video_url):
        raise VideoGenerationConfigError("wan2.6-flash video edit requires a public HTTP(S) source video URL. Local /mnt outputs or private files cannot be edited directly.")
    if reference_image_urls:
        raise VideoGenerationConfigError("wan2.6-flash video edit currently supports one source video only; reference images are not supported.")
    if seed is not None:
        raise VideoGenerationConfigError("wan2.6-flash video edit does not support seed. Omit seed.")

    endpoint = _resolve_video_endpoint(config["base_url"])
    payload: dict[str, Any] = {
        "model": _WAN26_FLASH_VIDEO_EDIT_MODEL,
        "prompt": prompt,
        "resolution": resolution,
        "duration": duration_seconds,
        "audio": bool(audio_setting),
        "watermark": bool(watermark),
        "metadata": {
            "reference_urls": [video_url],
        },
    }
    if negative_prompt and negative_prompt.strip():
        payload["negative_prompt"] = negative_prompt.strip()[:500]

    headers = {
        "Authorization": f"Bearer {config['api_key']}",
        "Content-Type": "application/json",
    }
    with httpx.Client(timeout=httpx.Timeout(120.0, connect=15.0)) as client:
        response = client.post(endpoint, headers=headers, json=payload)
        _raise_video_edit_api_error(response)
        response_json = response.json()

    items = _extract_video_items(response_json)
    if items:
        return items, response_json

    task_id = _extract_task_id(response_json)
    if task_id:
        return _poll_video_generation_task(endpoint=endpoint, task_id=task_id, api_key=config["api_key"])

    raise VideoGenerationConfigError("ToAPIs wan2.6-flash video edit API returned no video or task id.")


@tool("edit_video", parse_docstring=True)
def edit_video_tool(
    runtime: Runtime,
    prompt: str,
    video_url: str,
    tool_call_id: Annotated[str, InjectedToolCallId],
    reference_image_urls: list[str] | None = None,
    negative_prompt: str | None = None,
    resolution: str | None = None,
    ratio: str | None = None,
    duration_seconds: int | None = None,
    audio_setting: str | None = None,
    prompt_extend: bool = True,
    watermark: bool | None = None,
    seed: int | None = None,
) -> Command:
    """Edit an existing video with ToApis Wan2.6 Flash reference-video generation.

    Use this tool only after the user has explicitly confirmed the final video
    editing plan in the current conversation. Before calling this tool, summarize
    the source video, prompt, resolution, duration, audio setting, and
    watermark setting; then call
    `ask_clarification` with clarification_type="risk_confirmation", options
    ["确认生成", "取消"], and metadata={"video_generation_confirmation":
    {"mode": "video_edit", "source_video": video_url, "prompt": prompt,
    "reference_images": reference_image_urls, "resolution": resolution,
    "aspect_ratio": ratio, "duration_seconds": duration_seconds,
    "audio_setting": audio_setting, "watermark": watermark,
    "negative_prompt": negative_prompt}}.

    This tool calls ToApis asynchronously with model `wan2.6-flash`. The source
    video is submitted as a reference video in `metadata.reference_urls`.

    Required parameter rules:
    - `video_url` can be a public HTTP(S) URL, asset-library video id, or local
      `/mnt/user-data/...` uploaded/workspace/output video path. Local and
      asset-library videos are uploaded through ToApis `/uploads/videos`
      before the edit task is submitted.
    - `reference_image_urls` is not supported for wan2.6-flash video edit.
    - `negative_prompt` is optional and can describe unwanted content to avoid;
      keep it under 500 characters.
    - `resolution` must be "720p" or "1080p"; default comes from Settings.
    - `ratio` / `aspect_ratio` is not supported by wan2.6-flash video edit.
    - `duration_seconds` must be 5, 10, or 15; default comes from Settings.
    - `audio_setting` must be "true" or "false"; default comes from Settings.
      "true" requests audio generation and "false" disables it.
    - `prompt_extend` is kept for backward compatibility but is not sent to
      wan2.6-flash.
    - `watermark` should normally be false unless the user asks for a watermark.
    - `seed` is not supported by the current wan2.6-flash adapter.

    When NOT to use this tool:
    - Do not call it for text-to-video from scratch; use `generate_video`.
    - Do not call it before user confirmation.
    - Do not call it if the source video cannot be resolved to a public URL,
      asset-library video, or local thread video file.

    This tool submits an async media job and returns immediately with a job id.
    The backend continues editing in the background, saves completed videos into
    `/mnt/user-data/outputs/generated-videos`, and the chat UI polls the media
    job to show the video artifact when it is done.

    Args:
        prompt: Detailed edit instruction, including what to preserve and what to change.
        video_url: Public HTTP(S) source video URL, asset-library video id, or local `/mnt/user-data/...` video path.
        reference_image_urls: Not supported for the current wan2.6-flash video edit adapter.
        negative_prompt: Optional unwanted content to avoid, maximum 500 characters.
        resolution: Output resolution. Supported values: "720p", "1080p".
        ratio: Unsupported for wan2.6-flash video edit; omit it.
        duration_seconds: Output duration. Supported values: 5, 10, 15.
        audio_setting: Supported values: "true" or "false".
        prompt_extend: Backward-compatible parameter; not sent to wan2.6-flash.
        watermark: Whether to add a watermark.
        seed: Unsupported for wan2.6-flash video edit; omit it.
    """
    try:
        if not _has_recent_video_edit_confirmation(runtime):
            raise VideoGenerationConfigError("Video edit requires explicit user confirmation first. Ask the user to confirm the source video, prompt, reference images, resolution, ratio, duration, audio, watermark, and seed.")

        outputs_path = _get_outputs_path(runtime)
        config = _load_video_edit_config()
        resolved_resolution = _resolve_resolution(resolution, config["quality"])
        resolved_ratio = _resolve_ratio(ratio)
        resolved_duration = _resolve_duration(duration_seconds, config["default_duration"])
        resolved_audio = _resolve_audio_enabled(audio_setting, config["audio"])
        resolved_watermark = _resolve_watermark(watermark, config["watermark"])
        resolved_video_url = _resolve_source_video_url(runtime, video_url, config)

        thread_id = _get_thread_id(runtime)
        from app.gateway.media_jobs import submit_video_edit_job

        job = submit_video_edit_job(
            user_id=get_effective_user_id(),
            thread_id=thread_id,
            outputs_path=str(outputs_path),
            prompt=prompt.strip(),
            negative_prompt=negative_prompt,
            video_url=resolved_video_url,
            reference_image_urls=[],
            resolution=resolved_resolution,
            ratio=resolved_ratio,
            duration_seconds=resolved_duration,
            audio_setting=resolved_audio,
            prompt_extend=prompt_extend,
            watermark=resolved_watermark,
            seed=seed,
            config=config,
        )
        payload = {
            "media_jobs": [job],
            "generated_videos": [],
        }
        return Command(
            update={
                "messages": [
                    ToolMessage(
                        json.dumps(payload, ensure_ascii=False),
                        tool_call_id=tool_call_id,
                        name="edit_video",
                        additional_kwargs=payload,
                    )
                ],
            },
        )
    except Exception as exc:
        return Command(
            update={
                "messages": [
                    ToolMessage(
                        f"Error: {type(exc).__name__}: {exc}",
                        tool_call_id=tool_call_id,
                        name="edit_video",
                    )
                ]
            },
        )
