from __future__ import annotations

import json
import os
import random
import re
import time
import uuid
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any

import httpx
from langchain.tools import InjectedToolCallId, tool
from langchain_core.messages import ToolMessage
from langgraph.config import get_config
from langgraph.types import Command

from deerflow.agents.human_input import read_human_input_response
from deerflow.config.paths import VIRTUAL_PATH_PREFIX
from deerflow.runtime.user_context import get_effective_user_id
from deerflow.tools.toapis_video_adapters import build_text_to_video_payload
from deerflow.tools.types import Runtime

_VIDEO_OUTPUT_DIR = "generated-videos"
_MAX_VIDEO_BYTES = 500 * 1024 * 1024
_POLL_TIMEOUT_SECONDS = 600
_POLL_INITIAL_INTERVAL_SECONDS = 10.0
_SEEDANCE_ASPECT_RATIOS = {"21:9", "16:9", "4:3", "1:1", "3:4", "9:16", "adaptive"}
_SEEDANCE_MIN_DURATION_SECONDS = 4
_SEEDANCE_MAX_DURATION_SECONDS = 15
_VIDEO_CONFIRMATION_KEY = "video_generation_confirmation"
_CONFIRM_TEXTS = ("确认生成", "确认", "同意", "开始生成", "生成吧", "yes", "confirm", "approved")


class VideoGenerationConfigError(RuntimeError):
    pass


def _get_thread_id(runtime: Runtime) -> str | None:
    thread_id = runtime.context.get("thread_id") if runtime.context else None
    if thread_id:
        return thread_id

    runtime_config = getattr(runtime, "config", None) or {}
    thread_id = runtime_config.get("configurable", {}).get("thread_id")
    if thread_id:
        return thread_id

    try:
        return get_config().get("configurable", {}).get("thread_id")
    except RuntimeError:
        return None


def _get_outputs_path(runtime: Runtime) -> Path:
    thread_data = (runtime.state or {}).get("thread_data") or {}
    outputs_path = thread_data.get("outputs_path")
    if not outputs_path:
        raise VideoGenerationConfigError("Thread outputs path is not available.")
    return Path(outputs_path).resolve()


def _load_video_generation_config() -> dict[str, Any]:
    config: dict[str, Any] = {}
    try:
        from app.gateway.integrations_config import get_integrations_config_store

        user_id = get_effective_user_id()
        stored = get_integrations_config_store().load(user_id)
        section = stored.get("video_generation")
        if isinstance(section, dict):
            config.update(section)
    except Exception:
        config = {}

    return {
        "enabled": bool(config.get("enabled")) or os.getenv("VIDEO_GENERATION_ENABLED", "").lower() in {"1", "true", "yes", "on"},
        "base_url": (config.get("base_url") or os.getenv("VIDEO_GENERATION_BASE_URL") or "").strip(),
        "api_key": (config.get("api_key") or os.getenv("VIDEO_GENERATION_API_KEY") or "").strip(),
        "model": (config.get("model") or os.getenv("VIDEO_GENERATION_MODEL") or "seedance-2-mini").strip(),
        "default_aspect_ratio": (config.get("default_aspect_ratio") or os.getenv("VIDEO_GENERATION_DEFAULT_ASPECT_RATIO") or "9:16").strip(),
        "default_duration": config.get("default_duration") or os.getenv("VIDEO_GENERATION_DEFAULT_DURATION") or 6,
        "quality": (config.get("quality") or os.getenv("VIDEO_GENERATION_QUALITY") or "720p").strip(),
        "first_frame_model": (config.get("first_frame_model") or os.getenv("VIDEO_FIRST_FRAME_MODEL") or "seedance-2-mini").strip(),
        "first_frame_aspect_ratio": (config.get("first_frame_aspect_ratio") or os.getenv("VIDEO_FIRST_FRAME_DEFAULT_ASPECT_RATIO") or "16:9").strip(),
        "first_frame_duration": config.get("first_frame_duration") or os.getenv("VIDEO_FIRST_FRAME_DEFAULT_DURATION") or 5,
        "first_frame_quality": (config.get("first_frame_quality") or os.getenv("VIDEO_FIRST_FRAME_RESOLUTION") or "720p").strip(),
        "reference_image_model": (config.get("reference_image_model") or os.getenv("VIDEO_REFERENCE_IMAGE_MODEL") or "seedance-2-mini").strip(),
        "reference_image_aspect_ratio": (config.get("reference_image_aspect_ratio") or os.getenv("VIDEO_REFERENCE_IMAGE_DEFAULT_ASPECT_RATIO") or "16:9").strip(),
        "reference_image_duration": config.get("reference_image_duration") or os.getenv("VIDEO_REFERENCE_IMAGE_DEFAULT_DURATION") or 5,
        "reference_image_quality": (config.get("reference_image_quality") or os.getenv("VIDEO_REFERENCE_IMAGE_RESOLUTION") or "720p").strip(),
    }


def _resolve_video_endpoint(base_url: str) -> str:
    clean = base_url.rstrip("/")
    if not clean:
        raise VideoGenerationConfigError("Video generation base URL is not configured.")
    if clean.endswith("/videos/generations"):
        return clean
    if clean.endswith("/v1"):
        return f"{clean}/videos/generations"
    return f"{clean}/v1/videos/generations"


def _resolve_aspect_ratio(aspect_ratio: str | None, default_aspect_ratio: str) -> str:
    value = (aspect_ratio or "").strip() or default_aspect_ratio.strip() or "9:16"
    if value in _SEEDANCE_ASPECT_RATIOS:
        return value
    raise VideoGenerationConfigError("seedance-2-mini aspect_ratio must be one of: 21:9, 16:9, 4:3, 1:1, 3:4, 9:16, adaptive.")


def _resolve_duration(duration_seconds: int | None, default_duration: object) -> int:
    if duration_seconds is not None:
        value = int(duration_seconds)
    else:
        try:
            value = int(default_duration)
        except (TypeError, ValueError):
            value = 6
    if _SEEDANCE_MIN_DURATION_SECONDS <= value <= _SEEDANCE_MAX_DURATION_SECONDS:
        return value
    raise VideoGenerationConfigError("seedance-2-mini duration_seconds must be an integer from 4 to 15.")


def _compose_prompt(prompt: str, style_preset: str | None, negative_prompt: str | None) -> str:
    parts = [prompt.strip()]
    if style_preset and style_preset.strip():
        parts.append(f"Style direction: {style_preset.strip()}.")
    if negative_prompt and negative_prompt.strip():
        parts.append(f"Avoid: {negative_prompt.strip()}.")
    return "\n\n".join(part for part in parts if part)


def _message_text(message: object) -> str:
    content = getattr(message, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        text_parts: list[str] = []
        for part in content:
            if isinstance(part, str):
                text_parts.append(part)
            elif isinstance(part, dict) and isinstance(part.get("text"), str):
                text_parts.append(part["text"])
        return "\n".join(text_parts)
    return str(content or "")


def _has_recent_video_confirmation(runtime: Runtime) -> bool:
    return _latest_confirmed_video_generation_payload(runtime) is not None


def _read_video_confirmation_request(message: object) -> tuple[str, dict[str, Any]] | None:
    artifact = getattr(message, "artifact", None)
    if not isinstance(artifact, Mapping):
        return None
    raw_request = artifact.get("human_input")
    if not isinstance(raw_request, Mapping):
        return None
    if raw_request.get("version") != 1 or raw_request.get("kind") != "human_input_request":
        return None

    request_id = raw_request.get("request_id")
    metadata = raw_request.get("metadata")
    if not isinstance(request_id, str) or not isinstance(metadata, Mapping):
        return None

    payload = metadata.get(_VIDEO_CONFIRMATION_KEY)
    if not isinstance(payload, Mapping):
        if metadata.get("kind") == _VIDEO_CONFIRMATION_KEY:
            payload = metadata
        else:
            return None
    return request_id, dict(payload)


def _is_confirm_response(value: str, option_id: str | None = None) -> bool:
    if option_id == "option-1":
        return True
    normalized = value.strip().lower()
    return any(text.lower() in normalized for text in _CONFIRM_TEXTS)


def _latest_confirmed_video_generation_payload(
    runtime: Runtime,
    *,
    modes: set[str] | None = None,
) -> dict[str, Any] | None:
    messages = list((runtime.state or {}).get("messages") or [])[-32:]
    requests: dict[str, dict[str, Any]] = {}
    latest: dict[str, Any] | None = None
    for message in messages:
        request = _read_video_confirmation_request(message)
        if request:
            request_id, payload = request
            requests[request_id] = payload

        additional_kwargs = getattr(message, "additional_kwargs", None)
        response = read_human_input_response(additional_kwargs)
        if not response:
            continue

        option_id = response.get("option_id") if response.get("response_kind") == "option" else None
        if not _is_confirm_response(response.get("value", ""), option_id=option_id):
            continue

        payload = requests.get(response["request_id"])
        if payload is None:
            continue
        mode = payload.get("mode")
        if modes is None or not isinstance(mode, str) or mode in modes:
            latest = payload
    return latest


def _confirmed_string(payload: Mapping[str, Any] | None, *keys: str) -> str | None:
    if not payload:
        return None
    for key in keys:
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _confirmed_int(payload: Mapping[str, Any] | None, *keys: str) -> int | None:
    if not payload:
        return None
    for key in keys:
        value = payload.get(key)
        if value is None or value == "":
            continue
        if isinstance(value, str):
            text = value.strip().lower()
            for suffix in ("seconds", "second", "secs", "sec", "s", "秒"):
                if text.endswith(suffix):
                    text = text[: -len(suffix)].strip()
                    break
            value = text
        try:
            return int(float(value))
        except (TypeError, ValueError):
            continue
    return None


def _confirmed_bool(payload: Mapping[str, Any] | None, *keys: str) -> bool | None:
    if not payload:
        return None
    for key in keys:
        value = payload.get(key)
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in {"1", "true", "yes", "on", "确认", "是"}:
                return True
            if normalized in {"0", "false", "no", "off", "否"}:
                return False
    return None


def _extract_video_items(response_json: dict[str, Any]) -> list[dict[str, Any]]:
    direct_url = response_json.get("url") or response_json.get("video_url")
    if isinstance(direct_url, str):
        return [{"url": direct_url, "format": response_json.get("format")}]

    data = response_json.get("data")
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    if isinstance(data, dict):
        items = _extract_video_items(data)
        if items:
            return items

    result = response_json.get("result")
    if isinstance(result, dict):
        return _extract_video_items(result)
    if isinstance(result, str):
        return [{"url": result}]

    output = response_json.get("output")
    if isinstance(output, str):
        return [{"url": output}]
    if isinstance(output, dict):
        return _extract_video_items(output)
    if isinstance(output, list):
        return [{"url": item} if isinstance(item, str) else item for item in output if isinstance(item, (str, dict))]

    return []


def _call_video_generation_api(
    *,
    prompt: str,
    duration_seconds: int,
    aspect_ratio: str,
    config: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if not config["enabled"]:
        raise VideoGenerationConfigError("Video generation is not enabled in Settings > Config.")
    if not config["api_key"]:
        raise VideoGenerationConfigError("Video generation API key is not configured.")
    if not config["model"]:
        raise VideoGenerationConfigError("Video generation model is not configured.")

    endpoint = _resolve_video_endpoint(config["base_url"])
    payload = build_text_to_video_payload(
        model=config["model"],
        prompt=prompt,
        duration_seconds=duration_seconds,
        aspect_ratio=aspect_ratio,
        resolution=config["quality"],
    )
    if payload is None:
        payload = {
            "model": config["model"],
            "prompt": prompt,
            "duration": duration_seconds,
            "aspect_ratio": aspect_ratio,
        }
        if str(config["model"]).strip().lower().startswith("happyhorse"):
            payload["action"] = "text-to-video"
        if config["quality"]:
            payload["resolution"] = config["quality"]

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

    raise VideoGenerationConfigError("Video generation API returned no video or task id.")


def _poll_video_generation_task(*, endpoint: str, task_id: str, api_key: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    headers = {"Authorization": f"Bearer {api_key}"}
    task_url = f"{endpoint.rstrip('/')}/{task_id}"
    started_at = time.monotonic()
    interval = _POLL_INITIAL_INTERVAL_SECONDS
    time.sleep(5)

    with httpx.Client(timeout=httpx.Timeout(60.0, connect=15.0), follow_redirects=True) as client:
        while time.monotonic() - started_at < _POLL_TIMEOUT_SECONDS:
            response = client.get(task_url, headers=headers)
            if response.status_code == 429:
                retry_after = response.headers.get("Retry-After")
                try:
                    wait_seconds = float(retry_after) if retry_after else interval
                except ValueError:
                    wait_seconds = interval
                time.sleep(wait_seconds + random.uniform(0, 1))
                interval = min(interval * 1.5, 120.0)
                continue

            _raise_video_api_error(response)
            response_json = response.json()
            status = str(response_json.get("status", "")).lower()
            items = _extract_video_items(response_json)
            if items and status in {"", "completed", "succeeded", "success"}:
                return items, response_json
            if status in {"failed", "error", "cancelled", "canceled"}:
                error = response_json.get("error")
                if isinstance(error, dict):
                    message = error.get("message") or error.get("code") or error
                else:
                    message = error or response_json.get("message") or status
                raise VideoGenerationConfigError(f"Video generation task failed: {message}")

            time.sleep(interval + random.uniform(0, 1))
            interval = min(interval * 1.5, 120.0)

    raise VideoGenerationConfigError(f"Video generation task timed out after {_POLL_TIMEOUT_SECONDS} seconds.")


def _download_video(url: str, api_key: str, target: Path) -> None:
    headers = {}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    bytes_written = 0
    with httpx.stream("GET", url, headers=headers, timeout=httpx.Timeout(300.0, connect=15.0), follow_redirects=True) as response:
        _raise_video_api_error(response)
        with target.open("wb") as file:
            for chunk in response.iter_bytes(1024 * 1024):
                if not chunk:
                    continue
                bytes_written += len(chunk)
                if bytes_written > _MAX_VIDEO_BYTES:
                    raise VideoGenerationConfigError("Generated video is too large to save.")
                file.write(chunk)


def _video_extension(item: dict[str, Any], url: str) -> str:
    fmt = item.get("format")
    if isinstance(fmt, str) and re.match(r"^[A-Za-z0-9]+$", fmt):
        return f".{fmt.lower()}"
    suffix = Path(url.split("?", 1)[0]).suffix.lower()
    if suffix in {".mp4", ".webm", ".mov", ".m4v"}:
        return suffix
    return ".mp4"


def _save_generated_video(outputs_path: Path, item: dict[str, Any], index: int, api_key: str) -> str:
    url = item.get("url") or item.get("video_url")
    if not isinstance(url, str) or not url.strip():
        raise VideoGenerationConfigError("Video generation result did not include a usable video URL.")

    target_dir = outputs_path / _VIDEO_OUTPUT_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    suffix = _video_extension(item, url)
    filename = f"video-{timestamp}-{index + 1}-{uuid.uuid4().hex[:8]}{suffix}"
    target = (target_dir / filename).resolve()

    try:
        target.relative_to(outputs_path)
    except ValueError as exc:
        raise VideoGenerationConfigError("Generated video path escaped the outputs directory.") from exc

    _download_video(url, api_key, target)
    return f"{VIRTUAL_PATH_PREFIX}/outputs/{_VIDEO_OUTPUT_DIR}/{filename}"


def _raise_video_api_error(response: httpx.Response) -> None:
    try:
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        detail = _extract_http_error_detail(response)
        raise VideoGenerationConfigError(f"Video generation API returned HTTP {response.status_code}: {detail}") from exc


def _extract_http_error_detail(response: httpx.Response) -> str:
    try:
        data = response.json()
    except ValueError:
        text = response.text.strip()
        return text[:500] if text else response.reason_phrase

    error = data.get("error") if isinstance(data, dict) else None
    if isinstance(error, dict):
        message = error.get("message") or error.get("code") or error.get("type")
        return str(message or error)[:500]
    if isinstance(error, str):
        return error[:500]
    if isinstance(data, dict):
        message = data.get("message") or data.get("detail")
        if message:
            return str(message)[:500]
    return json.dumps(data, ensure_ascii=False)[:500]


@tool("generate_video", parse_docstring=True)
def generate_video_tool(
    runtime: Runtime,
    prompt: str,
    tool_call_id: Annotated[str, InjectedToolCallId],
    aspect_ratio: str | None = None,
    duration_seconds: int | None = None,
    style_preset: str | None = None,
    negative_prompt: str | None = None,
) -> Command:
    """Generate a video from a text prompt after explicit user confirmation.

    Use this tool only after the user has explicitly confirmed the final video
    generation settings in the current conversation. Before calling this tool,
    summarize the video settings and call `ask_clarification` with
    clarification_type="risk_confirmation", options ["确认生成", "取消"], and
    metadata={"video_generation_confirmation": {"mode": "text_to_video",
    "prompt": prompt, "aspect_ratio": aspect_ratio, "duration_seconds":
    duration_seconds, "model": configured model if known, "resolution":
    configured quality if known, "style_preset": style_preset,
    "negative_prompt": negative_prompt}}.

    If the user asks to change duration, aspect ratio, style, or prompt, update
    the proposed settings in natural language and ask for confirmation again.

    Parameter constraints for the current ToAPIs seedance-2-mini adapter:
    - aspect_ratio must be one of "21:9", "16:9", "4:3", "1:1", "3:4", "9:16", or "adaptive".
    - duration_seconds must be an integer from 4 to 15.
    - resolution is read from Settings and must be "480p" or "720p".

    When NOT to use this tool:
    - Do not call it for planning, drafting, or proposing video settings.
    - Do not call it before the user confirms generation.
    - Do not call it if the user chose cancel or asked to modify the settings.

    Notes:
    - This tool submits an async media job and returns immediately with a job id.
    - The backend continues generation in the background and saves completed
      videos into `/mnt/user-data/outputs/generated-videos`.
    - The chat UI polls the media job and shows the video artifact when it is done.

    Args:
        prompt: Detailed video generation prompt describing subject, scene, motion, camera movement, style, and important visual details.
        aspect_ratio: Video aspect ratio. Supported values: "21:9", "16:9", "4:3", "1:1", "3:4", "9:16", "adaptive".
        duration_seconds: Video duration in seconds. Supported range for seedance-2-mini: 4 to 15.
        style_preset: Optional style direction, such as "cinematic", "short-video", "documentary", "anime", or "product".
        negative_prompt: Optional description of unwanted elements to avoid in the generated video.
    """
    try:
        confirmed = _latest_confirmed_video_generation_payload(runtime, modes={"text_to_video"})
        if confirmed is None:
            raise VideoGenerationConfigError("Video generation requires explicit user confirmation first. Ask the user to confirm the final prompt, aspect ratio, duration, model, and resolution before calling generate_video.")

        outputs_path = _get_outputs_path(runtime)
        config = _load_video_generation_config()
        locked_prompt = _confirmed_string(confirmed, "prompt") or prompt
        locked_aspect_ratio = _confirmed_string(confirmed, "aspect_ratio", "ratio") or aspect_ratio
        locked_duration = _confirmed_int(confirmed, "duration_seconds", "duration")
        locked_style_preset = _confirmed_string(confirmed, "style_preset") or style_preset
        locked_negative_prompt = _confirmed_string(confirmed, "negative_prompt") or negative_prompt
        resolved_aspect_ratio = _resolve_aspect_ratio(locked_aspect_ratio, config["default_aspect_ratio"])
        resolved_duration = _resolve_duration(
            locked_duration if locked_duration is not None else duration_seconds,
            config["default_duration"],
        )
        final_prompt = _compose_prompt(locked_prompt, locked_style_preset, locked_negative_prompt)
        thread_id = _get_thread_id(runtime)
        from app.gateway.media_jobs import submit_video_generation_job

        job = submit_video_generation_job(
            user_id=get_effective_user_id(),
            thread_id=thread_id,
            outputs_path=str(outputs_path),
            prompt=locked_prompt,
            final_prompt=final_prompt,
            aspect_ratio=resolved_aspect_ratio,
            duration_seconds=resolved_duration,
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
                        name="generate_video",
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
                        name="generate_video",
                    )
                ]
            },
        )
