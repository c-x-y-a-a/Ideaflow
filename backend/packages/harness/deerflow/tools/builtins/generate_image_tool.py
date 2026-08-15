from __future__ import annotations

import base64
import json
import os
import random
import re
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Any

import httpx
from langchain.tools import InjectedToolCallId, tool
from langchain_core.messages import ToolMessage
from langgraph.config import get_config
from langgraph.types import Command

from app.gateway.asset_library.store import get_asset_library_store
from deerflow.agents.human_input import read_human_input_response
from deerflow.config.paths import VIRTUAL_PATH_PREFIX
from deerflow.runtime.user_context import get_effective_user_id, resolve_runtime_user_id
from deerflow.tools.types import Runtime

_IMAGE_OUTPUT_DIR = "generated-images"
_MAX_COUNT = 4
_MAX_IMAGE_BYTES = 25 * 1024 * 1024
_MAX_REFERENCE_IMAGE_BYTES = 10 * 1024 * 1024
_POLL_TIMEOUT_SECONDS = 180
_POLL_INITIAL_INTERVAL_SECONDS = 5.0
_ASPECT_RATIO_TO_SIZE = {
    "1:1": "1024x1024",
    "16:9": "1792x1024",
    "9:16": "1024x1792",
    "4:3": "1024x768",
    "3:4": "768x1024",
}
_PIXEL_SIZE_TO_RATIO = {
    "1024x1024": "1:1",
    "1792x1024": "16:9",
    "1024x1792": "9:16",
    "1024x768": "4:3",
    "768x1024": "3:4",
}
_SAFE_SIZE_RE = re.compile(r"^\d{2,5}x\d{2,5}$")
_SAFE_RATIO_RE = re.compile(r"^\d{1,2}:\d{1,2}$")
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
_MAX_REFERENCE_ASSETS = 6
_MAX_REFERENCE_DESCRIPTION_CHARS = 500
_SUPPORTED_REFERENCE_MIME_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}


class ImageGenerationConfigError(RuntimeError):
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
        raise ImageGenerationConfigError("Thread outputs path is not available.")
    return Path(outputs_path).resolve()


def _load_image_generation_config() -> dict[str, Any]:
    config: dict[str, Any] = {}
    try:
        from app.gateway.integrations_config import get_integrations_config_store

        user_id = get_effective_user_id()
        stored = get_integrations_config_store().load(user_id)
        section = stored.get("image_generation")
        if isinstance(section, dict):
            config.update(section)
    except Exception:
        config = {}

    return {
        "enabled": bool(config.get("enabled")) or os.getenv("IMAGE_GENERATION_ENABLED", "").lower() in {"1", "true", "yes", "on"},
        "base_url": (config.get("base_url") or os.getenv("IMAGE_GENERATION_BASE_URL") or "").strip(),
        "api_key": (config.get("api_key") or os.getenv("IMAGE_GENERATION_API_KEY") or "").strip(),
        "model": (config.get("model") or os.getenv("IMAGE_GENERATION_MODEL") or "").strip(),
        "default_size": (config.get("default_size") or os.getenv("IMAGE_GENERATION_DEFAULT_SIZE") or "1024x1024").strip(),
        "quality": (config.get("quality") or os.getenv("IMAGE_GENERATION_QUALITY") or "").strip(),
    }


def _resolve_image_endpoint(base_url: str) -> str:
    clean = base_url.rstrip("/")
    if not clean:
        raise ImageGenerationConfigError("Image generation base URL is not configured.")
    if clean.endswith("/images/generations"):
        return clean
    if clean.endswith("/v1"):
        return f"{clean}/images/generations"
    return f"{clean}/v1/images/generations"


def _resolve_image_upload_endpoint(base_url: str) -> str:
    clean = base_url.rstrip("/")
    if not clean:
        raise ImageGenerationConfigError("Image generation base URL is not configured.")
    if clean.endswith("/images/generations"):
        return f"{clean[: -len('/images/generations')]}/uploads/images"
    if clean.endswith("/v1"):
        return f"{clean}/uploads/images"
    return f"{clean}/v1/uploads/images"


def _is_toapis_config(config: dict[str, Any]) -> bool:
    return True


def _validate_provider_payload(config: dict[str, Any]) -> None:
    return


def _resolve_size(aspect_ratio: str, default_size: str, config: dict[str, Any]) -> str:
    ratio_or_size = aspect_ratio.strip()
    if _is_toapis_config(config):
        if _SAFE_RATIO_RE.match(ratio_or_size):
            return ratio_or_size
        if ratio_or_size in _PIXEL_SIZE_TO_RATIO:
            return _PIXEL_SIZE_TO_RATIO[ratio_or_size]
        default = default_size.strip()
        if _SAFE_RATIO_RE.match(default):
            return default
        if default in _PIXEL_SIZE_TO_RATIO:
            return _PIXEL_SIZE_TO_RATIO[default]
        return "1:1"

    if _SAFE_SIZE_RE.match(ratio_or_size):
        return ratio_or_size
    if ratio_or_size in _ASPECT_RATIO_TO_SIZE:
        return _ASPECT_RATIO_TO_SIZE[ratio_or_size]
    if _SAFE_SIZE_RE.match(default_size):
        return default_size
    return "1024x1024"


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


def _has_recent_image_confirmation(runtime: Runtime) -> bool:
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


def _clean_reference_asset_ids(reference_asset_ids: list[str] | None) -> list[str]:
    if not reference_asset_ids:
        return []
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw_asset_id in reference_asset_ids[:_MAX_REFERENCE_ASSETS]:
        asset_id = str(raw_asset_id or "").strip()
        if asset_id and asset_id not in seen:
            seen.add(asset_id)
            cleaned.append(asset_id)
    return cleaned


def _load_reference_asset_summaries(
    runtime: Runtime,
    reference_asset_ids: list[str],
) -> list[dict[str, Any]]:
    if not reference_asset_ids:
        return []

    user_id = resolve_runtime_user_id(runtime)
    store = get_asset_library_store()
    summaries: list[dict[str, Any]] = []
    for asset_id in reference_asset_ids:
        asset = store.get_asset(user_id, asset_id)
        if asset is None:
            raise ImageGenerationConfigError(f"Reference asset not found: {asset_id}")
        description = (
            str(asset.get("effective_description") or "").strip()
            or str(asset.get("manual_description") or "").strip()
            or str(asset.get("ai_description") or "").strip()
            or str(asset.get("notes") or "").strip()
        )
        summaries.append(
            {
                "asset_id": asset.get("id"),
                "title": asset.get("title") or asset.get("filename") or "Untitled asset",
                "asset_type": asset.get("asset_type") or "",
                "category": asset.get("category") or "",
                "tags": asset.get("tags") or [],
                "description": _clip_reference_description(description),
                "preview_url": asset.get("preview_url") or "",
            }
        )
    return summaries


def _load_reference_image_assets(
    runtime: Runtime,
    reference_asset_ids: list[str],
) -> list[dict[str, Any]]:
    if not reference_asset_ids:
        raise ImageGenerationConfigError("At least one reference_asset_id is required.")

    user_id = resolve_runtime_user_id(runtime)
    store = get_asset_library_store()
    files_dir = store.files_dir(user_id).resolve()
    assets: list[dict[str, Any]] = []
    for asset_id in reference_asset_ids:
        asset = store.get_asset(user_id, asset_id)
        if asset is None:
            raise ImageGenerationConfigError(f"Reference asset not found: {asset_id}")
        if asset.get("asset_type") != "image":
            raise ImageGenerationConfigError(f"Reference asset is not an image: {asset_id}")

        stored_filename = str(asset.get("stored_filename") or "")
        path = (files_dir / stored_filename).resolve()
        try:
            path.relative_to(files_dir)
        except ValueError as exc:
            raise ImageGenerationConfigError(f"Invalid reference asset path: {asset_id}") from exc
        if not path.is_file():
            raise ImageGenerationConfigError(f"Reference asset file is missing: {asset_id}")
        if path.stat().st_size > _MAX_REFERENCE_IMAGE_BYTES:
            raise ImageGenerationConfigError(
                f"Reference image is too large for upload: {asset_id}. Keep each image under 10 MB."
            )

        mime_type = str(asset.get("mime_type") or "").strip().lower()
        if mime_type not in _SUPPORTED_REFERENCE_MIME_TYPES:
            detected = _detect_image_mime_from_file(path)
            mime_type = detected or mime_type
        if mime_type not in _SUPPORTED_REFERENCE_MIME_TYPES:
            raise ImageGenerationConfigError(
                f"Unsupported reference image type for {asset_id}: {mime_type or 'unknown'}"
            )

        assets.append({**asset, "_path": path, "_mime_type": mime_type})
    return assets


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


def _compose_reference_prompt(prompt: str, reference_assets: list[dict[str, Any]]) -> str:
    if not reference_assets:
        return prompt
    reference_lines = []
    for index, asset in enumerate(reference_assets, start=1):
        tags = ", ".join(str(tag) for tag in asset.get("tags") or [])
        description = str(asset.get("description") or "").strip()
        parts = [
            f"{index}. {asset.get('title')}",
            f"type={asset.get('asset_type')}",
            f"category={asset.get('category') or 'none'}",
        ]
        if tags:
            parts.append(f"tags={tags}")
        if description:
            parts.append(f"description={description}")
        reference_lines.append("; ".join(parts))
    return (
        f"{prompt}\n\n"
        "Reference asset notes from the user's asset library. Use them as visual guidance; "
        "do not invent that you directly inspected pixels unless the generation provider supports reference images:\n"
        + "\n".join(reference_lines)
    )


def _clip_reference_description(value: str) -> str:
    cleaned = " ".join(value.split())
    if len(cleaned) <= _MAX_REFERENCE_DESCRIPTION_CHARS:
        return cleaned
    return f"{cleaned[: _MAX_REFERENCE_DESCRIPTION_CHARS - 1]}..."


def _extract_image_items(response_json: dict[str, Any]) -> list[dict[str, Any]]:
    direct_item: dict[str, Any] = {}
    for key in ("b64_json", "url", "image_url"):
        value = response_json.get(key)
        if isinstance(value, str):
            direct_item[key] = value
    if direct_item:
        return [direct_item]

    data = response_json.get("data")
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    if isinstance(data, dict):
        items = _extract_image_items(data)
        if items:
            return items

    images = response_json.get("images")
    if isinstance(images, list):
        return [item for item in images if isinstance(item, dict)]

    output = response_json.get("output")
    if isinstance(output, str):
        return [{"url": output}]
    if isinstance(output, dict):
        items = _extract_image_items(output)
        if items:
            return items
    if isinstance(output, list):
        items: list[dict[str, Any]] = []
        for item in output:
            if isinstance(item, str):
                items.append({"url": item})
            elif isinstance(item, dict):
                nested_items = _extract_image_items(item)
                items.extend(nested_items or [item])
        if items:
            return items

    result = response_json.get("result")
    if isinstance(result, dict):
        return _extract_image_items(result)
    if isinstance(result, str):
        return [{"url": result}]

    return []


def _decode_data_url(data_url: str) -> bytes | None:
    if not data_url.startswith("data:image/") or "," not in data_url:
        return None
    _, encoded = data_url.split(",", 1)
    return base64.b64decode(encoded)


def _download_image(url: str, api_key: str) -> bytes:
    data_url = _decode_data_url(url)
    if data_url is not None:
        return data_url

    headers = {}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    with httpx.Client(timeout=httpx.Timeout(90.0, connect=15.0), follow_redirects=True) as client:
        response = client.get(url, headers=headers)
        response.raise_for_status()
        return response.content


def _image_extension(image_bytes: bytes) -> str:
    if image_bytes.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if image_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if len(image_bytes) >= 12 and image_bytes.startswith(b"RIFF") and image_bytes[8:12] == b"WEBP":
        return ".webp"
    return ".png"


def _save_generated_image(outputs_path: Path, image_bytes: bytes, index: int) -> str:
    if len(image_bytes) > _MAX_IMAGE_BYTES:
        raise ImageGenerationConfigError("Generated image is too large to save.")

    target_dir = outputs_path / _IMAGE_OUTPUT_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    suffix = _image_extension(image_bytes)
    filename = f"image-{timestamp}-{index + 1}-{uuid.uuid4().hex[:8]}{suffix}"
    target = (target_dir / filename).resolve()

    try:
        target.relative_to(outputs_path)
    except ValueError as exc:
        raise ImageGenerationConfigError("Generated image path escaped the outputs directory.") from exc

    target.write_bytes(image_bytes)
    return f"{VIRTUAL_PATH_PREFIX}/outputs/{_IMAGE_OUTPUT_DIR}/{filename}"


def _call_image_generation_api(
    *,
    prompt: str,
    count: int,
    size: str,
    config: dict[str, Any],
    image_urls: list[str] | None = None,
) -> list[dict[str, Any]]:
    if not config["enabled"]:
        raise ImageGenerationConfigError("Image generation is not enabled in Settings > Config.")
    if not config["api_key"]:
        raise ImageGenerationConfigError("Image generation API key is not configured.")
    if not config["model"]:
        raise ImageGenerationConfigError("Image generation model is not configured.")
    _validate_provider_payload(config)

    endpoint = _resolve_image_endpoint(config["base_url"])
    payload: dict[str, Any] = {
        "model": config["model"],
        "prompt": prompt,
        "n": count,
        "size": size,
    }
    if image_urls:
        payload["image_urls"] = image_urls
    if config["quality"]:
        if _is_toapis_config(config):
            payload["metadata"] = {"resolution": config["quality"]}
        else:
            payload["quality"] = config["quality"]

    headers = {
        "Authorization": f"Bearer {config['api_key']}",
        "Content-Type": "application/json",
    }
    with httpx.Client(timeout=httpx.Timeout(120.0, connect=15.0)) as client:
        response = client.post(endpoint, headers=headers, json=payload)
        _raise_image_api_error(response)
        response_json = response.json()

    items = _extract_image_items(response_json)
    if items:
        return items

    task_id = response_json.get("id") or response_json.get("task_id")
    if isinstance(task_id, str) and task_id:
        return _poll_image_generation_task(
            endpoint=endpoint,
            task_id=task_id,
            api_key=config["api_key"],
        )

    raise ImageGenerationConfigError("Image generation API returned no images or task id.")


def _upload_reference_images_for_generation(
    *,
    assets: list[dict[str, Any]],
    config: dict[str, Any],
) -> list[str]:
    if not assets:
        return []
    if not _is_toapis_config(config):
        raise ImageGenerationConfigError(
            "Image-to-image from asset library currently uses ToAPIs /v1/uploads/images and image_urls."
        )

    endpoint = _resolve_image_upload_endpoint(config["base_url"])
    headers = {"Authorization": f"Bearer {config['api_key']}"}
    uploaded_urls: list[str] = []
    with httpx.Client(timeout=httpx.Timeout(120.0, connect=15.0), follow_redirects=True) as client:
        for asset in assets:
            path = asset["_path"]
            mime_type = asset["_mime_type"]
            with path.open("rb") as file_handle:
                response = client.post(
                    endpoint,
                    headers=headers,
                    files={"file": (path.name, file_handle, mime_type)},
                )
            _raise_image_api_error(response)
            url = _extract_uploaded_image_url(response.json())
            if not url:
                raise ImageGenerationConfigError(
                    f"Image upload API returned no URL for reference asset {asset.get('id')}"
                )
            uploaded_urls.append(url)
    return uploaded_urls


def _extract_uploaded_image_url(response_json: dict[str, Any]) -> str | None:
    for key in ("url", "image_url", "file_url"):
        value = response_json.get(key)
        if isinstance(value, str) and value:
            return value
    data = response_json.get("data")
    if isinstance(data, dict):
        nested = _extract_uploaded_image_url(data)
        if nested:
            return nested
    result = response_json.get("result")
    if isinstance(result, dict):
        nested = _extract_uploaded_image_url(result)
        if nested:
            return nested
    return None


def _poll_image_generation_task(*, endpoint: str, task_id: str, api_key: str) -> list[dict[str, Any]]:
    headers = {"Authorization": f"Bearer {api_key}"}
    task_url = f"{endpoint.rstrip('/')}/{task_id}"
    started_at = time.monotonic()
    interval = _POLL_INITIAL_INTERVAL_SECONDS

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
                interval = min(interval * 1.5, 30.0)
                continue

            _raise_image_api_error(response)
            response_json = response.json()
            status = str(response_json.get("status", "")).lower()
            items = _extract_image_items(response_json)
            if items and status in {"", "completed", "succeeded", "success"}:
                return items
            if status in {"failed", "error", "cancelled", "canceled"}:
                error = response_json.get("error")
                if isinstance(error, dict):
                    message = error.get("message") or error.get("code") or error
                else:
                    message = error or response_json.get("message") or status
                raise ImageGenerationConfigError(f"Image generation task failed: {message}")

            time.sleep(interval + random.uniform(0, 1))
            interval = min(interval * 1.5, 30.0)

    raise ImageGenerationConfigError(f"Image generation task timed out after {_POLL_TIMEOUT_SECONDS} seconds.")


def _raise_image_api_error(response: httpx.Response) -> None:
    try:
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        detail = _extract_http_error_detail(response)
        raise ImageGenerationConfigError(f"Image generation API returned HTTP {response.status_code}: {detail}") from exc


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


def _save_image_generation_result(
    *,
    runtime: Runtime,
    tool_call_id: str,
    tool_name: str,
    prompt: str,
    aspect_ratio: str,
    size: str,
    image_items: list[dict[str, Any]],
    count: int,
    api_key: str,
    reference_assets: list[dict[str, Any]] | None = None,
) -> Command:
    outputs_path = _get_outputs_path(runtime)
    generated_paths: list[str] = []
    for index, item in enumerate(image_items[:count]):
        if isinstance(item.get("b64_json"), str):
            image_bytes = base64.b64decode(item["b64_json"])
        elif isinstance(item.get("url"), str):
            image_bytes = _download_image(item["url"], api_key)
        elif isinstance(item.get("image_url"), str):
            image_bytes = _download_image(item["image_url"], api_key)
        else:
            continue
        generated_paths.append(_save_generated_image(outputs_path, image_bytes, index))

    if not generated_paths:
        raise ImageGenerationConfigError("Image generation API response did not include usable image data.")

    thread_id = _get_thread_id(runtime)
    payload = {
        "generated_images": [
            {
                "path": path,
                "prompt": prompt,
                "aspect_ratio": aspect_ratio,
                "size": size,
                "thread_id": thread_id,
                **({"reference_assets": reference_assets} if reference_assets else {}),
            }
            for path in generated_paths
        ]
    }
    return Command(
        update={
            "artifacts": generated_paths,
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


@tool("generate_image", parse_docstring=True)
def generate_image_tool(
    runtime: Runtime,
    prompt: str,
    tool_call_id: Annotated[str, InjectedToolCallId],
    aspect_ratio: str = "1:1",
    count: int = 1,
    style_preset: str | None = None,
    negative_prompt: str | None = None,
) -> Command:
    """Generate new images from a text prompt and present them in the chat.

    Use this tool when the user asks to create, draw, render, design, or generate
    a new visual asset, such as a video thumbnail, storyboard frame, scene concept,
    character image, product visual, poster, cover image, or social media image.

    When NOT to use this tool:
    - Do not use it to search for existing images on the web.
    - Do not use it to analyze or describe an existing image.
    - Do not use it to edit an existing image; use a dedicated image editing tool if available.
    - Do not use it when asset-library reference images should be used; use generate_image_from_assets instead.
    - Do not call it when the user only wants text planning, copywriting, or prompt advice.

    Notes:
    - The tool saves generated images into `/mnt/user-data/outputs/generated-images`.
    - The tool returns artifact paths that the chat UI can preview and download.

    Args:
        prompt: Detailed image generation prompt describing the subject, scene, style, composition, lighting, and important visual details.
        aspect_ratio: Desired image aspect ratio or explicit size. Supported ratios: "1:1", "16:9", "9:16", "4:3", "3:4". Explicit sizes like "1024x1024" are also accepted.
        count: Number of images to generate. Use 1 by default. Maximum 4.
        style_preset: Optional style direction, such as "photorealistic", "cinematic", "illustration", "anime", "product", or "poster".
        negative_prompt: Optional description of unwanted elements to avoid in the generated image.
    """
    try:
        safe_count = min(max(int(count), 1), _MAX_COUNT)
        config = _load_image_generation_config()
        size = _resolve_size(aspect_ratio, config["default_size"], config)
        final_prompt = _compose_prompt(prompt, style_preset, negative_prompt)
        image_items = _call_image_generation_api(
            prompt=final_prompt,
            count=safe_count,
            size=size,
            config=config,
        )
        return _save_image_generation_result(
            runtime=runtime,
            tool_call_id=tool_call_id,
            tool_name="generate_image",
            prompt=prompt,
            aspect_ratio=aspect_ratio,
            size=size,
            image_items=image_items,
            count=safe_count,
            api_key=config["api_key"],
        )
    except Exception as exc:
        return Command(
            update={
                "messages": [
                    ToolMessage(
                        f"Error: {type(exc).__name__}: {exc}",
                        tool_call_id=tool_call_id,
                        name="generate_image",
                    )
                ]
            },
        )


@tool("generate_image_from_assets", parse_docstring=True)
def generate_image_from_assets_tool(
    runtime: Runtime,
    prompt: str,
    reference_asset_ids: list[str],
    tool_call_id: Annotated[str, InjectedToolCallId],
    aspect_ratio: str = "1:1",
    count: int = 1,
    style_preset: str | None = None,
    negative_prompt: str | None = None,
) -> Command:
    """Generate images using selected asset-library images as visual references.

    Use this tool for image-to-image or reference-image generation, such as
    creating a new image based on an existing character, scene, product, room,
    screenshot, or photo from the user's asset library.

    Required workflow:
    - Search or list the asset library first.
    - Call `prepare_image_generation` with the same prompt, aspect_ratio, count,
      style settings, and reference_asset_ids so the user can see the selected
      assets in the chat UI.
    - Call `ask_clarification` and wait for explicit user confirmation.
    - Only after confirmation, call this tool.

    When NOT to use this tool:
    - Do not use it for plain text-to-image generation; use generate_image.
    - Do not pass uploaded files or web image URLs directly. This tool only
      accepts asset-library image asset ids.
    - Do not call it before the user confirms the final settings.

    Args:
        prompt: Detailed image generation prompt describing the desired output.
        reference_asset_ids: Exact image asset ids selected from the asset library.
        aspect_ratio: Desired image aspect ratio. Supported ratios include "1:1", "16:9", "9:16", "4:3", and "3:4".
        count: Number of images to generate. Use 1 by default. Maximum 4.
        style_preset: Optional style direction.
        negative_prompt: Optional unwanted elements to avoid.
    """
    try:
        cleaned_reference_asset_ids = _clean_reference_asset_ids(reference_asset_ids)
        if not cleaned_reference_asset_ids:
            raise ImageGenerationConfigError("reference_asset_ids is required for generate_image_from_assets.")
        if not _has_recent_image_confirmation(runtime):
            raise ImageGenerationConfigError(
                "Image-to-image generation requires explicit user confirmation first. "
                "Call prepare_image_generation, then ask_clarification with options ['确认生成', '取消'], "
                "and wait for the user's confirmation before calling generate_image_from_assets."
            )

        safe_count = min(max(int(count), 1), _MAX_COUNT)
        config = _load_image_generation_config()
        size = _resolve_size(aspect_ratio, config["default_size"], config)
        reference_assets = _load_reference_asset_summaries(runtime, cleaned_reference_asset_ids)
        reference_image_assets = _load_reference_image_assets(runtime, cleaned_reference_asset_ids)
        uploaded_image_urls = _upload_reference_images_for_generation(
            assets=reference_image_assets,
            config=config,
        )
        final_prompt = _compose_prompt(prompt, style_preset, negative_prompt)
        final_prompt = _compose_reference_prompt(final_prompt, reference_assets)
        image_items = _call_image_generation_api(
            prompt=final_prompt,
            count=safe_count,
            size=size,
            config=config,
            image_urls=uploaded_image_urls,
        )
        return _save_image_generation_result(
            runtime=runtime,
            tool_call_id=tool_call_id,
            tool_name="generate_image_from_assets",
            prompt=prompt,
            aspect_ratio=aspect_ratio,
            size=size,
            image_items=image_items,
            count=safe_count,
            api_key=config["api_key"],
            reference_assets=reference_assets,
        )
    except Exception as exc:
        return Command(
            update={
                "messages": [
                    ToolMessage(
                        f"Error: {type(exc).__name__}: {exc}",
                        tool_call_id=tool_call_id,
                        name="generate_image_from_assets",
                    )
                ]
            },
        )
