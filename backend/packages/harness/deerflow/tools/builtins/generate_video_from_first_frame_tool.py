from __future__ import annotations

import base64
import binascii
import io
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

from deerflow.config.paths import VIRTUAL_PATH_PREFIX, get_paths
from deerflow.runtime.user_context import get_effective_user_id, resolve_runtime_user_id
from deerflow.tools.builtins.generate_video_tool import (
    VideoGenerationConfigError,
    _confirmed_bool,
    _confirmed_int,
    _confirmed_string,
    _extract_video_items,
    _get_outputs_path,
    _get_thread_id,
    _latest_confirmed_video_generation_payload,
    _load_video_generation_config,
    _poll_video_generation_task,
    _raise_video_api_error,
    _resolve_video_endpoint,
)
from deerflow.tools.toapis_video_adapters import (
    build_image_to_video_payload,
    build_reference_to_video_payload,
)
from deerflow.tools.types import Runtime

_MAX_FIRST_FRAME_BYTES = 10 * 1024 * 1024
_SEEDANCE_ASPECT_RATIOS = {"21:9", "16:9", "4:3", "1:1", "3:4", "9:16", "adaptive"}
_SEEDANCE_RESOLUTIONS = {"480p", "720p"}
_SEEDANCE_MIN_DURATION_SECONDS = 4
_SEEDANCE_MAX_DURATION_SECONDS = 15
_TOAPIS_UPLOAD_MIME_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}
_MIME_TO_EXTENSION = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
}


def _load_video_first_frame_config() -> dict[str, Any]:
    base = _load_video_generation_config()
    stored_first_frame_model = ""
    try:
        from app.gateway.integrations_config import get_integrations_config_store

        user_id = get_effective_user_id()
        stored = get_integrations_config_store().load(user_id)
        section = stored.get("video_generation")
        if isinstance(section, dict):
            stored_first_frame_model = str(section.get("first_frame_model") or "").strip()
    except Exception:
        stored_first_frame_model = ""

    return {
        **base,
        "enabled": bool(base.get("enabled")) or os.getenv("VIDEO_FIRST_FRAME_ENABLED", "").lower() in {"1", "true", "yes", "on"},
        "base_url": (os.getenv("VIDEO_FIRST_FRAME_BASE_URL") or base.get("base_url") or "").strip(),
        "api_key": (os.getenv("VIDEO_FIRST_FRAME_API_KEY") or base.get("api_key") or "").strip(),
        "model": (os.getenv("VIDEO_FIRST_FRAME_MODEL") or stored_first_frame_model or base.get("first_frame_model") or "seedance-2-mini").strip(),
        "quality": (os.getenv("VIDEO_FIRST_FRAME_RESOLUTION") or base.get("first_frame_quality") or base.get("quality") or "720p").strip(),
        "default_duration": os.getenv("VIDEO_FIRST_FRAME_DEFAULT_DURATION") or base.get("first_frame_duration") or base.get("default_duration") or 5,
        "default_aspect_ratio": os.getenv("VIDEO_FIRST_FRAME_DEFAULT_ASPECT_RATIO") or base.get("first_frame_aspect_ratio") or base.get("default_aspect_ratio") or "16:9",
    }


def _load_video_reference_image_config() -> dict[str, Any]:
    base = _load_video_generation_config()
    stored_reference_image_model = ""
    try:
        from app.gateway.integrations_config import get_integrations_config_store

        user_id = get_effective_user_id()
        stored = get_integrations_config_store().load(user_id)
        section = stored.get("video_generation")
        if isinstance(section, dict):
            stored_reference_image_model = str(section.get("reference_image_model") or "").strip()
    except Exception:
        stored_reference_image_model = ""

    return {
        **base,
        "enabled": bool(base.get("enabled")) or os.getenv("VIDEO_REFERENCE_IMAGE_ENABLED", "").lower() in {"1", "true", "yes", "on"},
        "base_url": (os.getenv("VIDEO_REFERENCE_IMAGE_BASE_URL") or base.get("base_url") or "").strip(),
        "api_key": (os.getenv("VIDEO_REFERENCE_IMAGE_API_KEY") or base.get("api_key") or "").strip(),
        "model": (os.getenv("VIDEO_REFERENCE_IMAGE_MODEL") or stored_reference_image_model or base.get("reference_image_model") or "seedance-2-mini").strip(),
        "quality": (os.getenv("VIDEO_REFERENCE_IMAGE_RESOLUTION") or base.get("reference_image_quality") or base.get("first_frame_quality") or base.get("quality") or "720p").strip(),
        "default_duration": os.getenv("VIDEO_REFERENCE_IMAGE_DEFAULT_DURATION") or base.get("reference_image_duration") or base.get("first_frame_duration") or base.get("default_duration") or 5,
        "default_aspect_ratio": os.getenv("VIDEO_REFERENCE_IMAGE_DEFAULT_ASPECT_RATIO") or base.get("reference_image_aspect_ratio") or base.get("first_frame_aspect_ratio") or base.get("default_aspect_ratio") or "16:9",
    }


def _resolve_resolution(resolution: str | None, default_resolution: str) -> str:
    value = (resolution or default_resolution or "720p").strip().lower()
    if value in _SEEDANCE_RESOLUTIONS:
        return value
    raise VideoGenerationConfigError('seedance-2-mini resolution must be "480p" or "720p".')


def _resolve_ratio(ratio: str | None, default_ratio: str | None) -> str | None:
    value = (ratio or default_ratio or "").strip()
    if not value:
        return "16:9"
    if value in _SEEDANCE_ASPECT_RATIOS:
        return value
    raise VideoGenerationConfigError("seedance-2-mini ratio must be one of: 21:9, 16:9, 4:3, 1:1, 3:4, 9:16, adaptive.")


def _resolve_duration(duration_seconds: int | None, default_duration: object) -> int:
    if duration_seconds is not None:
        value = int(duration_seconds)
    else:
        try:
            value = int(default_duration)
        except (TypeError, ValueError):
            value = 5
    if _SEEDANCE_MIN_DURATION_SECONDS <= value <= _SEEDANCE_MAX_DURATION_SECONDS:
        return value
    raise VideoGenerationConfigError("seedance-2-mini duration_seconds must be an integer from 4 to 15.")


def _is_happyhorse_model(config: dict[str, Any]) -> bool:
    model = str(config.get("model") or "").strip().lower()
    return model.startswith("happyhorse")


def _is_toapis_config(config: dict[str, Any]) -> bool:
    return True


def _is_public_or_data_image(value: str) -> bool:
    return value.strip().lower().startswith(("http://", "https://", "data:image/"))


def _resolve_first_frame_image(runtime: Runtime, first_frame_image: str, config: dict[str, Any]) -> str:
    value = (first_frame_image or "").strip()
    if not value:
        raise VideoGenerationConfigError("first_frame_image is required.")
    if value.lower().startswith(("http://", "https://")):
        return value
    if value.lower().startswith("data:image/"):
        if _is_toapis_config(config):
            return _upload_data_image_to_toapis(value, config)
        return value

    actual_path = _resolve_asset_library_image_path(runtime, value) or _resolve_thread_image_path(runtime, value)
    if not actual_path.is_file():
        raise VideoGenerationConfigError(f"First-frame image file not found: {first_frame_image}")
    if actual_path.stat().st_size > _MAX_FIRST_FRAME_BYTES:
        raise VideoGenerationConfigError("First-frame image is too large. Keep it under 10 MB.")

    mime_type = _detect_image_mime_from_file(actual_path) or mimetypes.guess_type(actual_path.name)[0] or ""
    if mime_type not in _TOAPIS_UPLOAD_MIME_TYPES:
        raise VideoGenerationConfigError("First-frame image must be a JPEG, PNG, WebP, or GIF image.")

    if _is_toapis_config(config):
        return _upload_image_file_to_toapis(actual_path, mime_type, config)

    raise VideoGenerationConfigError("ToAPIs image upload is required for local first-frame images.")


def _resolve_toapis_image_upload_endpoint(base_url: str) -> str:
    clean = base_url.rstrip("/")
    if not clean:
        raise VideoGenerationConfigError("ToAPIs base URL is not configured.")
    if clean.endswith("/uploads/images"):
        return clean
    for suffix in ("/videos/generations", "/images/generations"):
        if clean.endswith(suffix):
            return f"{clean[: -len(suffix)]}/uploads/images"
    if clean.endswith("/v1"):
        return f"{clean}/uploads/images"
    return f"{clean}/v1/uploads/images"


def _upload_image_file_to_toapis(path: Path, mime_type: str, config: dict[str, Any]) -> str:
    if not config.get("api_key"):
        raise VideoGenerationConfigError("ToAPIs image upload requires an API key.")
    if mime_type not in _TOAPIS_UPLOAD_MIME_TYPES:
        raise VideoGenerationConfigError("ToAPIs image upload supports JPEG, PNG, WebP, and GIF images.")

    endpoint = _resolve_toapis_image_upload_endpoint(str(config.get("base_url") or ""))
    headers = {"Authorization": f"Bearer {config['api_key']}"}
    with httpx.Client(timeout=httpx.Timeout(120.0, connect=15.0), follow_redirects=True) as client:
        with path.open("rb") as file_handle:
            response = client.post(
                endpoint,
                headers=headers,
                files={"file": (path.name, file_handle, mime_type)},
            )
        _raise_video_api_error(response)
        url = _extract_toapis_uploaded_image_url(response.json())
    if not url:
        raise VideoGenerationConfigError("ToAPIs image upload API returned no image URL.")
    return url


def _upload_data_image_to_toapis(data_url: str, config: dict[str, Any]) -> str:
    if not config.get("api_key"):
        raise VideoGenerationConfigError("ToAPIs image upload requires an API key.")
    try:
        header, encoded = data_url.split(",", 1)
    except ValueError as exc:
        raise VideoGenerationConfigError("Invalid data:image URL.") from exc
    mime_type = header.split(";", 1)[0].removeprefix("data:").strip().lower()
    if mime_type not in _TOAPIS_UPLOAD_MIME_TYPES:
        raise VideoGenerationConfigError("ToAPIs image upload supports JPEG, PNG, WebP, and GIF images.")
    try:
        image_bytes = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise VideoGenerationConfigError("Invalid base64 image data.") from exc
    if len(image_bytes) > _MAX_FIRST_FRAME_BYTES:
        raise VideoGenerationConfigError("First-frame image is too large. Keep it under 10 MB.")

    extension = _MIME_TO_EXTENSION.get(mime_type, ".png")
    endpoint = _resolve_toapis_image_upload_endpoint(str(config.get("base_url") or ""))
    headers = {"Authorization": f"Bearer {config['api_key']}"}
    file_body = io.BytesIO(image_bytes)
    with httpx.Client(timeout=httpx.Timeout(120.0, connect=15.0), follow_redirects=True) as client:
        response = client.post(
            endpoint,
            headers=headers,
            files={"file": (f"first-frame{extension}", file_body, mime_type)},
        )
        _raise_video_api_error(response)
        url = _extract_toapis_uploaded_image_url(response.json())
    if not url:
        raise VideoGenerationConfigError("ToAPIs image upload API returned no image URL.")
    return url


def _extract_toapis_uploaded_image_url(response_json: dict[str, Any]) -> str | None:
    for key in ("url", "image_url", "file_url"):
        value = response_json.get(key)
        if isinstance(value, str) and value:
            return value
    data = response_json.get("data")
    if isinstance(data, dict):
        nested = _extract_toapis_uploaded_image_url(data)
        if nested:
            return nested
    result = response_json.get("result")
    if isinstance(result, dict):
        nested = _extract_toapis_uploaded_image_url(result)
        if nested:
            return nested
    return None


def _resolve_thread_image_path(runtime: Runtime, image_path: str) -> Path:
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

    stripped = image_path.lstrip("/")
    virtual_prefix = VIRTUAL_PATH_PREFIX.lstrip("/")
    if stripped == virtual_prefix or stripped.startswith(virtual_prefix + "/"):
        actual_path = get_paths().resolve_virtual_path(thread_id, image_path, user_id=user_id)
    else:
        actual_path = Path(image_path).expanduser().resolve()

    resolved = actual_path.resolve()
    for allowed_dir in allowed_dirs:
        try:
            resolved.relative_to(allowed_dir)
            return resolved
        except ValueError:
            continue
    raise VideoGenerationConfigError("First-frame image must be a public URL, data:image URL, asset-library image id, or a file under /mnt/user-data/uploads, /mnt/user-data/workspace, or /mnt/user-data/outputs.")


def _resolve_asset_library_image_path(runtime: Runtime, image_ref: str) -> Path | None:
    asset_id = _extract_asset_library_id(image_ref)
    if not asset_id:
        return None

    from app.gateway.asset_library.store import get_asset_library_store

    user_id = resolve_runtime_user_id(runtime)
    store = get_asset_library_store()
    asset = store.get_asset(user_id, asset_id)
    if asset is None:
        raise VideoGenerationConfigError(f"Asset-library image not found: {asset_id}")
    if asset.get("asset_type") != "image":
        raise VideoGenerationConfigError(f"Asset-library item is not an image: {asset_id}")

    files_dir = store.files_dir(user_id).resolve()
    stored_filename = str(asset.get("stored_filename") or "")
    path = (files_dir / stored_filename).resolve()
    try:
        path.relative_to(files_dir)
    except ValueError as exc:
        raise VideoGenerationConfigError(f"Invalid asset-library image path: {asset_id}") from exc
    return path


def _extract_asset_library_id(image_ref: str) -> str | None:
    value = image_ref.strip()
    if value.startswith("asset-library:"):
        value = value.split(":", 1)[1].strip()
    if re.fullmatch(r"asset-[A-Za-z0-9_-]+", value):
        return value
    return None


def _detect_image_mime_from_file(path: Path) -> str | None:
    try:
        header = path.read_bytes()[:16]
    except OSError:
        return None
    if header.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(header) >= 12 and header.startswith(b"RIFF") and header[8:12] == b"WEBP":
        return "image/webp"
    if header.startswith(b"GIF87a") or header.startswith(b"GIF89a"):
        return "image/gif"
    return None


def _safe_first_frame_summary(first_frame_image: str) -> str:
    value = first_frame_image.strip()
    if value.startswith("data:image/"):
        return value.split(",", 1)[0] + ",<base64 omitted>"
    return value[:500]


def _confirmed_string_list(payload: dict[str, Any] | None, key: str) -> list[str] | None:
    if not payload:
        return None
    value = payload.get(key)
    if not isinstance(value, list):
        return None
    items = [item.strip() for item in value if isinstance(item, str) and item.strip()]
    return items or None


def _call_video_first_frame_api(
    *,
    prompt: str,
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
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if not config["enabled"]:
        if provider_action == "reference-to-video":
            raise VideoGenerationConfigError("Reference-image video generation is not enabled in Settings > Config or VIDEO_REFERENCE_IMAGE_ENABLED.")
        raise VideoGenerationConfigError("First-frame video generation is not enabled in Settings > Config or VIDEO_FIRST_FRAME_ENABLED.")
    if not config["api_key"]:
        if provider_action == "reference-to-video":
            raise VideoGenerationConfigError("Reference-image video generation API key is not configured.")
        raise VideoGenerationConfigError("First-frame video generation API key is not configured.")
    if not config["model"]:
        if provider_action == "reference-to-video":
            raise VideoGenerationConfigError("Reference-image video generation model is not configured.")
        raise VideoGenerationConfigError("First-frame video generation model is not configured.")
    if not _is_public_or_data_image(first_frame_url):
        raise VideoGenerationConfigError("first_frame_url must be a public HTTP(S) image URL or data:image base64 URL.")

    if _is_happyhorse_model(config):
        return _call_happyhorse_image_video_api(
            prompt=prompt,
            image_url=first_frame_url,
            negative_prompt=negative_prompt,
            resolution=resolution,
            ratio=ratio,
            duration_seconds=duration_seconds,
            watermark=watermark,
            seed=seed,
            config=config,
            action=provider_action,
        )

    endpoint = _resolve_video_endpoint(config["base_url"])
    final_prompt = prompt.strip()
    if negative_prompt and negative_prompt.strip():
        final_prompt = f"{final_prompt}\n\nAvoid: {negative_prompt.strip()[:500]}"

    if provider_action == "reference-to-video":
        payload = build_reference_to_video_payload(
            model=config["model"],
            prompt=final_prompt,
            reference_image_urls=[first_frame_url],
            duration_seconds=duration_seconds,
            aspect_ratio=ratio,
            resolution=resolution,
        )
    else:
        payload = build_image_to_video_payload(
            model=config["model"],
            prompt=final_prompt,
            image_url=first_frame_url,
            duration_seconds=duration_seconds,
            aspect_ratio=ratio,
            resolution=resolution,
        )
    if payload is None:
        payload = {
            "model": config["model"],
            "prompt": final_prompt,
            "duration": duration_seconds,
            "resolution": resolution,
            "watermark": bool(watermark),
        }
        if provider_action == "reference-to-video":
            payload["reference_images"] = [first_frame_url]
        else:
            payload["image_urls"] = [first_frame_url]
        if ratio:
            payload["aspect_ratio"] = ratio
        if seed is not None:
            payload["seed"] = int(seed)
        if prompt_extend is not None:
            payload["prompt_extend"] = bool(prompt_extend)

    headers = {
        "Authorization": f"Bearer {config['api_key']}",
        "Content-Type": "application/json",
    }
    with httpx.Client(timeout=httpx.Timeout(120.0, connect=15.0)) as client:
        response = client.post(endpoint, headers=headers, json=payload)
        _raise_video_api_error(response)
        response_json = response.json()

    items = _extract_video_items(response_json)
    if items:
        return items, response_json

    task_id = response_json.get("id") or response_json.get("task_id")
    if isinstance(task_id, str) and task_id:
        return _poll_video_generation_task(endpoint=endpoint, task_id=task_id, api_key=config["api_key"])

    raise VideoGenerationConfigError("ToAPIs image-to-video API returned no video or task id.")


def _call_happyhorse_image_video_api(
    *,
    prompt: str,
    image_url: str,
    negative_prompt: str | None,
    resolution: str,
    ratio: str | None,
    duration_seconds: int,
    watermark: bool,
    seed: int | None,
    config: dict[str, Any],
    action: str,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    endpoint = _resolve_video_endpoint(config["base_url"])
    final_prompt = prompt.strip()
    if negative_prompt and negative_prompt.strip():
        final_prompt = f"{final_prompt}\n\nAvoid: {negative_prompt.strip()[:500]}"

    payload: dict[str, Any] = {
        "model": config["model"] or "happyhorse-1.1",
        "action": action,
        "prompt": final_prompt,
        "duration": duration_seconds,
        "resolution": resolution,
        "watermark": bool(watermark),
    }
    if action == "reference-to-video":
        payload["reference_images"] = [image_url]
    else:
        payload["image_urls"] = [image_url]
    if ratio:
        payload["aspect_ratio"] = ratio
    if seed is not None:
        payload["seed"] = int(seed)

    headers = {
        "Authorization": f"Bearer {config['api_key']}",
        "Content-Type": "application/json",
    }
    with httpx.Client(timeout=httpx.Timeout(120.0, connect=15.0)) as client:
        response = client.post(endpoint, headers=headers, json=payload)
        _raise_video_api_error(response)
        response_json = response.json()

    items = _extract_video_items(response_json)
    if items:
        return items, response_json

    task_id = response_json.get("id") or response_json.get("task_id")
    if isinstance(task_id, str) and task_id:
        return _poll_video_generation_task(endpoint=endpoint, task_id=task_id, api_key=config["api_key"])

    raise VideoGenerationConfigError("HappyHorse video API returned no video or task id.")


def _submit_image_guided_video_job(
    *,
    runtime: Runtime,
    prompt: str,
    image_path_or_url: str,
    config: dict[str, Any],
    negative_prompt: str | None,
    resolution: str | None,
    ratio: str | None,
    duration_seconds: int | None,
    prompt_extend: bool,
    watermark: bool,
    seed: int | None,
    provider_action: str = "image-to-video",
    job_title: str = "First-frame video generation",
    image_parameter_name: str = "first_frame_image",
) -> dict[str, Any]:
    outputs_path = _get_outputs_path(runtime)
    resolved_resolution = _resolve_resolution(resolution, config["quality"])
    resolved_ratio = _resolve_ratio(ratio, config.get("default_aspect_ratio"))
    resolved_duration = _resolve_duration(duration_seconds, config["default_duration"])
    image_url = _resolve_first_frame_image(runtime, image_path_or_url, config)
    thread_id = _get_thread_id(runtime)

    from app.gateway.media_jobs import submit_video_first_frame_job

    return submit_video_first_frame_job(
        user_id=get_effective_user_id(),
        thread_id=thread_id,
        outputs_path=str(outputs_path),
        prompt=prompt.strip(),
        first_frame_image=_safe_first_frame_summary(image_path_or_url),
        first_frame_url=image_url,
        negative_prompt=negative_prompt,
        resolution=resolved_resolution,
        ratio=resolved_ratio,
        duration_seconds=resolved_duration,
        prompt_extend=prompt_extend,
        watermark=watermark,
        seed=seed,
        config=config,
        provider_action=provider_action,
        job_title=job_title,
        image_parameter_name=image_parameter_name,
    )


def _media_job_command(*, job: dict[str, Any], tool_call_id: str, tool_name: str) -> Command:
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
                    name=tool_name,
                    additional_kwargs=payload,
                )
            ],
        },
    )


def _error_command(*, exc: Exception, tool_call_id: str, tool_name: str) -> Command:
    return Command(
        update={
            "messages": [
                ToolMessage(
                    f"Error: {type(exc).__name__}: {exc}",
                    tool_call_id=tool_call_id,
                    name=tool_name,
                )
            ]
        },
    )


@tool("generate_video_from_first_frame", parse_docstring=True)
def generate_video_from_first_frame_tool(
    runtime: Runtime,
    prompt: str,
    first_frame_image: str,
    tool_call_id: Annotated[str, InjectedToolCallId],
    negative_prompt: str | None = None,
    resolution: str | None = None,
    ratio: str | None = None,
    duration_seconds: int | None = None,
    prompt_extend: bool = True,
    watermark: bool = False,
    seed: int | None = None,
) -> Command:
    """Generate a video that starts from a confirmed first-frame image.

    Use this tool only when the user explicitly wants the supplied image to be
    the first frame / starting frame of the video, for example "首帧生视频",
    "让这张图动起来", "从这张图开始", "make this exact image move", or
    "preserve this image as frame 1". Do not use it for loose style, character,
    object, or scene reference requests; use `generate_video_from_reference_image`
    for those instead.

    Before calling this tool, summarize the exact first-frame image, prompt,
    ratio, duration, resolution, model, prompt_extend, watermark, and seed if
    any; then call `ask_clarification` with clarification_type="risk_confirmation",
    options ["确认生成", "取消"], and metadata={"video_generation_confirmation":
    {"mode": "first_frame_to_video", "first_frame_image": first_frame_image,
    "prompt": prompt, "aspect_ratio": ratio, "duration_seconds":
    duration_seconds, "resolution": resolution, "prompt_extend":
    prompt_extend, "watermark": watermark, "seed": seed, "negative_prompt":
    negative_prompt}}. Only call this tool after the user confirms.

    Parameter constraints for the current ToAPIs seedance-2-mini adapter:
    - resolution must be "480p" or "720p".
    - ratio must be one of "21:9", "16:9", "4:3", "1:1", "3:4", "9:16", or "adaptive".
    - duration_seconds must be an integer from 4 to 15.

    Args:
        prompt: Motion and scene prompt describing what should happen after the first frame.
        first_frame_image: Public HTTP(S) image URL, data:image base64 URL,
            asset-library image id, or local `/mnt/user-data/...`
            uploaded/workspace/output image path to use as the exact first
            frame. When ToAPIs is configured, asset/local/data images are
            uploaded through ToAPIs before video generation.
        negative_prompt: Optional unwanted content to avoid, maximum 500 characters.
        resolution: Output resolution. Supported values for seedance-2-mini: "480p", "720p".
        ratio: Output aspect ratio. Supported values: "21:9", "16:9", "4:3", "1:1", "3:4", "9:16", "adaptive".
        duration_seconds: Output duration in seconds. Supported range for seedance-2-mini: 4 to 15.
        prompt_extend: Whether the configured ToAPIs model should extend the prompt when supported.
        watermark: Whether to add provider watermark. Keep false unless the user asks.
        seed: Optional random seed for reproducibility.
    """
    tool_name = "generate_video_from_first_frame"
    try:
        confirmed = _latest_confirmed_video_generation_payload(runtime, modes={"first_frame_to_video"})
        if confirmed is None:
            raise VideoGenerationConfigError("First-frame video generation requires explicit user confirmation first. Ask the user to confirm the first frame, prompt, ratio, duration, resolution, model, watermark, and seed.")
        locked_prompt = _confirmed_string(confirmed, "prompt") or prompt
        locked_first_frame_image = _confirmed_string(confirmed, "first_frame_image") or first_frame_image
        locked_negative_prompt = _confirmed_string(confirmed, "negative_prompt") or negative_prompt
        locked_resolution = _confirmed_string(confirmed, "resolution", "quality") or resolution
        locked_ratio = _confirmed_string(confirmed, "aspect_ratio", "ratio") or ratio
        locked_duration = _confirmed_int(confirmed, "duration_seconds", "duration")
        locked_prompt_extend = _confirmed_bool(confirmed, "prompt_extend")
        locked_watermark = _confirmed_bool(confirmed, "watermark")
        locked_seed = _confirmed_int(confirmed, "seed")
        job = _submit_image_guided_video_job(
            runtime=runtime,
            prompt=locked_prompt,
            image_path_or_url=locked_first_frame_image,
            config=_load_video_first_frame_config(),
            negative_prompt=locked_negative_prompt,
            resolution=locked_resolution,
            ratio=locked_ratio,
            duration_seconds=locked_duration if locked_duration is not None else duration_seconds,
            prompt_extend=locked_prompt_extend if locked_prompt_extend is not None else prompt_extend,
            watermark=locked_watermark if locked_watermark is not None else watermark,
            seed=locked_seed if locked_seed is not None else seed,
            provider_action="image-to-video",
            job_title="First-frame video generation",
            image_parameter_name="first_frame_image",
        )
        return _media_job_command(job=job, tool_call_id=tool_call_id, tool_name=tool_name)
    except Exception as exc:
        return _error_command(exc=exc, tool_call_id=tool_call_id, tool_name=tool_name)


@tool("generate_video_from_reference_image", parse_docstring=True)
def generate_video_from_reference_image_tool(
    runtime: Runtime,
    prompt: str,
    reference_image: str,
    tool_call_id: Annotated[str, InjectedToolCallId],
    negative_prompt: str | None = None,
    resolution: str | None = None,
    ratio: str | None = None,
    duration_seconds: int | None = None,
    prompt_extend: bool = True,
    watermark: bool = False,
    seed: int | None = None,
) -> Command:
    """Generate a video guided by a reference image and motion prompt.

    Use this tool when the user wants the supplied image as a reference for
    character identity, object appearance, art style, color mood, composition,
    or scene guidance, but does not require the image to be the exact first
    frame. Typical wording includes "参考图生视频", "参考这张图的风格/场景/角色",
    "use this as visual reference", or "generate a similar video based on this
    image". If the user says the video must start from that exact image or that
    the image must be frame 1, use `generate_video_from_first_frame` instead.

    The tool submits the request to the configured ToAPIs video endpoint. Treat
    the semantic intent as reference-guided generation, not locked-first-frame
    generation.

    Before calling this tool, summarize the exact reference image, prompt,
    ratio, duration, resolution, model, prompt_extend, watermark, and seed if
    any; then call `ask_clarification` with clarification_type="risk_confirmation",
    options ["确认生成", "取消"], and metadata={"video_generation_confirmation":
    {"mode": "reference_image_to_video", "reference_images": [reference_image],
    "prompt": prompt, "aspect_ratio": ratio, "duration_seconds":
    duration_seconds, "resolution": resolution, "prompt_extend":
    prompt_extend, "watermark": watermark, "seed": seed, "negative_prompt":
    negative_prompt}}.

    Parameter constraints for the current ToAPIs seedance-2-mini adapter:
    - resolution must be "480p" or "720p".
    - ratio must be one of "21:9", "16:9", "4:3", "1:1", "3:4", "9:16", or "adaptive".
    - duration_seconds must be an integer from 4 to 15.

    Args:
        prompt: Motion and scene prompt describing the desired video while using the reference image for guidance.
        reference_image: Public HTTP(S) image URL, data:image base64 URL,
            asset-library image id, or local `/mnt/user-data/...`
            uploaded/workspace/output image path. When ToAPIs is configured,
            asset/local/data images are uploaded through ToAPIs before video
            generation.
        negative_prompt: Optional unwanted content to avoid, maximum 500 characters.
        resolution: Output resolution. Supported values for seedance-2-mini: "480p", "720p".
        ratio: Output aspect ratio. Supported values: "21:9", "16:9", "4:3", "1:1", "3:4", "9:16", "adaptive".
        duration_seconds: Output duration in seconds. Supported range for seedance-2-mini: 4 to 15.
        prompt_extend: Whether the configured ToAPIs model should extend the prompt when supported.
        watermark: Whether to add provider watermark. Keep false unless the user asks.
        seed: Optional random seed for reproducibility.
    """
    tool_name = "generate_video_from_reference_image"
    try:
        confirmed = _latest_confirmed_video_generation_payload(runtime, modes={"reference_image_to_video"})
        if confirmed is None:
            raise VideoGenerationConfigError("Reference-image video generation requires explicit user confirmation first. Ask the user to confirm the reference image, prompt, ratio, duration, resolution, model, watermark, and seed.")
        confirmed_reference_images = _confirmed_string_list(confirmed, "reference_images")
        locked_prompt = _confirmed_string(confirmed, "prompt") or prompt
        locked_reference_image = confirmed_reference_images[0] if confirmed_reference_images else _confirmed_string(confirmed, "reference_image", "first_frame_image") or reference_image
        locked_negative_prompt = _confirmed_string(confirmed, "negative_prompt") or negative_prompt
        locked_resolution = _confirmed_string(confirmed, "resolution", "quality") or resolution
        locked_ratio = _confirmed_string(confirmed, "aspect_ratio", "ratio") or ratio
        locked_duration = _confirmed_int(confirmed, "duration_seconds", "duration")
        locked_prompt_extend = _confirmed_bool(confirmed, "prompt_extend")
        locked_watermark = _confirmed_bool(confirmed, "watermark")
        locked_seed = _confirmed_int(confirmed, "seed")
        job = _submit_image_guided_video_job(
            runtime=runtime,
            prompt=locked_prompt,
            image_path_or_url=locked_reference_image,
            config=_load_video_reference_image_config(),
            negative_prompt=locked_negative_prompt,
            resolution=locked_resolution,
            ratio=locked_ratio,
            duration_seconds=locked_duration if locked_duration is not None else duration_seconds,
            prompt_extend=locked_prompt_extend if locked_prompt_extend is not None else prompt_extend,
            watermark=locked_watermark if locked_watermark is not None else watermark,
            seed=locked_seed if locked_seed is not None else seed,
            provider_action="reference-to-video",
            job_title="参考图生视频任务",
            image_parameter_name="reference_image",
        )
        return _media_job_command(job=job, tool_call_id=tool_call_id, tool_name=tool_name)
    except Exception as exc:
        return _error_command(exc=exc, tool_call_id=tool_call_id, tool_name=tool_name)
