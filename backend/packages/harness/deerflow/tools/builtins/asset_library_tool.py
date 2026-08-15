from __future__ import annotations

import base64
import json
import mimetypes
from typing import Annotated
from typing import Any

from langchain.tools import InjectedToolCallId, tool
from langchain_core.messages import ToolMessage
from langgraph.types import Command

from app.gateway.asset_library.store import get_asset_library_store
from deerflow.runtime.user_context import resolve_runtime_user_id
from deerflow.tools.types import Runtime

_MAX_RESULTS = 12
_MAX_DESCRIPTION_CHARS = 700
_MAX_IMAGE_BYTES = 20 * 1024 * 1024


@tool("list_asset_library", parse_docstring=True)
def list_asset_library_tool(
    runtime: Runtime,
    asset_type: str = "all",
    category: str | None = None,
    limit: int = 20,
) -> str:
    """List the user's asset library as a compact catalog.

    Use this tool first when the user wants to use existing asset-library
    materials but has not named an exact asset_id. It shows which images/videos
    exist so you can choose candidates deliberately before loading one.

    Args:
        asset_type: "all", "image", or "video".
        category: Optional exact category filter. Leave empty unless the user
            clearly named a category.
        limit: Maximum number of assets to list. Use 20 by default.
    """
    try:
        user_id = resolve_runtime_user_id(runtime)
        assets = get_asset_library_store().list_assets(
            user_id,
            query=None,
            asset_type=_clean_asset_type(asset_type),
            category=(category or "").strip() or None,
            limit=max(1, min(int(limit), 50)),
            offset=0,
        )
        if not assets:
            return (
                "Asset library is empty for the current user context. "
                "If the frontend shows assets, the run may be using a different logged-in user/session."
            )
        return json.dumps(
            {
                "assets": [_format_asset(asset, compact=True) for asset in assets],
                "next_step": "Choose an asset_id and call load_asset_from_library for full details. Keep include_image=false unless a real vision-capable chat model is active.",
            },
            ensure_ascii=False,
            indent=2,
        )
    except Exception as exc:
        return f"Error: {type(exc).__name__}: {exc}"


@tool("search_asset_library", parse_docstring=True)
def search_asset_library_tool(
    runtime: Runtime,
    query: str | None = None,
    asset_type: str = "all",
    category: str | None = None,
    tag: str | None = None,
    limit: int = 8,
) -> str:
    """Search the user's asset library for reusable image and video materials.

    Use this tool when the user asks to use existing assets, references,
    characters, scenes, product images, visual materials, video footage, or
    asset-library素材 while writing prompts, planning images/videos, or choosing
    reference materials. Search before generating images when the user says
    "用资产库", "参考已有素材", "找一张参考图", "用某个角色/场景素材", or similar.

    This tool returns metadata and descriptions only. It helps you know which
    assets exist and how they can be used. If image generation later supports
    reference images, pass the returned asset_id to that tool; otherwise fold
    the asset description into the prompt and clearly tell the user which asset
    you referenced.

    Args:
        query: Natural-language search query, such as "大学宿舍小猫自拍参考图".
        asset_type: "all", "image", or "video".
        category: Optional exact category filter.
        tag: Optional exact tag filter.
        limit: Maximum number of results to return. Use 5-8 by default.
    """
    try:
        user_id = resolve_runtime_user_id(runtime)
        store = get_asset_library_store()
        assets = store.list_assets(
            user_id,
            query=(query or "").strip() or None,
            asset_type=_clean_asset_type(asset_type),
            category=(category or "").strip() or None,
            tag=(tag or "").strip() or None,
            limit=_clean_limit(limit),
            offset=0,
        )
        if not assets:
            fallback_assets = store.list_assets(
                user_id,
                query=None,
                asset_type=_clean_asset_type(asset_type),
                category=(category or "").strip() or None,
                tag=(tag or "").strip() or None,
                limit=_clean_limit(limit),
                offset=0,
            )
            if fallback_assets:
                return json.dumps(
                    {
                        "note": "No exact asset-library match for the query. Returning recent filtered assets as candidates instead.",
                        "assets": [_format_asset(asset) for asset in fallback_assets[:_MAX_RESULTS]],
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            relaxed_assets = store.list_assets(
                user_id,
                query=None,
                asset_type=_clean_asset_type(asset_type),
                category=None,
                tag=None,
                limit=_clean_limit(limit),
                offset=0,
            )
            if relaxed_assets:
                return json.dumps(
                    {
                        "note": "No assets matched the query/category/tag filters. Returning recent assets of the requested type as candidates instead.",
                        "assets": [_format_asset(asset) for asset in relaxed_assets[:_MAX_RESULTS]],
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            return (
                "Asset library search returned no assets for the current user context. "
                "If the frontend shows assets, the run may be using a different logged-in user/session."
            )

        results = [_format_asset(asset) for asset in assets[:_MAX_RESULTS]]
        return json.dumps({"assets": results}, ensure_ascii=False, indent=2)
    except Exception as exc:
        return f"Error: {type(exc).__name__}: {exc}"


@tool("load_asset_from_library", parse_docstring=True)
def load_asset_from_library_tool(
    runtime: Runtime,
    asset_id: str,
    tool_call_id: Annotated[str, InjectedToolCallId],
    include_image: bool = False,
) -> Command:
    """Load one selected asset from the asset library.

    Use this after `list_asset_library` or `search_asset_library` returns an
    asset_id that looks relevant. By default this returns metadata and
    descriptions only, which works with text-only LLMs. Set `include_image=true`
    only when the current chat model is confirmed to support image inputs.
    For videos, this MVP returns metadata and descriptions only.

    Args:
        asset_id: The exact asset_id returned by list_asset_library or search_asset_library.
        include_image: Whether to inject image pixels into the next model call for image assets. Use false unless a real VLM/image-input chat model is active.
    """
    try:
        cleaned_asset_id = asset_id.strip()
        if not cleaned_asset_id:
            return _tool_message_command("Error: asset_id is empty.", tool_call_id)

        user_id = resolve_runtime_user_id(runtime)
        store = get_asset_library_store()
        asset = store.get_asset(user_id, cleaned_asset_id)
        if asset is None:
            return _tool_message_command("Error: Asset not found for the current user context.", tool_call_id)

        payload = {"asset": _format_asset(asset, compact=False)}
        updates: dict[str, Any] = {
            "messages": [
                ToolMessage(
                    json.dumps(payload, ensure_ascii=False, indent=2),
                    tool_call_id=tool_call_id,
                    name="load_asset_from_library",
                    additional_kwargs=payload,
                )
            ]
        }

        if include_image and asset.get("asset_type") == "image":
            image_payload = _read_asset_image(user_id, asset)
            updates["viewed_images"] = {
                f"asset-library:{cleaned_asset_id}": image_payload,
            }

        return Command(update=updates)
    except Exception as exc:
        return _tool_message_command(f"Error: {type(exc).__name__}: {exc}", tool_call_id)


def _clean_asset_type(value: str | None) -> str | None:
    cleaned = (value or "all").strip().lower()
    if cleaned in {"image", "video", "all"}:
        return cleaned
    return "all"


def _clean_limit(value: int | None) -> int:
    if value is None:
        return 8
    return max(1, min(int(value), _MAX_RESULTS))


def _format_asset(asset: dict[str, Any], *, compact: bool = False) -> dict[str, Any]:
    manual_description = str(asset.get("manual_description") or "").strip()
    ai_description = str(asset.get("ai_description") or "").strip()
    effective_description = str(asset.get("effective_description") or "").strip()
    notes = str(asset.get("notes") or "").strip()
    description = effective_description or manual_description or ai_description or notes
    formatted = {
        "asset_id": asset.get("id"),
        "title": asset.get("title"),
        "asset_type": asset.get("asset_type"),
        "category": asset.get("category") or "",
        "tags": asset.get("tags") or [],
        "description": _clip(description),
        "description_source": asset.get("description_source") or "none",
        "analysis_status": asset.get("analysis_status") or "skipped",
        "filename": asset.get("filename"),
        "preview_url": asset.get("preview_url"),
        "createdAt": asset.get("createdAt"),
    }
    if compact:
        return formatted
    formatted.update(
        {
            "manual_description": manual_description,
            "ai_description": ai_description,
            "effective_description": effective_description,
            "notes": notes,
            "mime_type": asset.get("mime_type"),
            "size_bytes": asset.get("size_bytes"),
        }
    )
    return formatted


def _clip(value: str) -> str:
    cleaned = " ".join(value.split())
    if len(cleaned) <= _MAX_DESCRIPTION_CHARS:
        return cleaned
    return f"{cleaned[: _MAX_DESCRIPTION_CHARS - 1]}..."


def _read_asset_image(user_id: str, asset: dict[str, Any]) -> dict[str, str]:
    store = get_asset_library_store()
    stored_filename = str(asset.get("stored_filename") or "")
    files_dir = store.files_dir(user_id).resolve()
    path = (files_dir / stored_filename).resolve()
    try:
        path.relative_to(files_dir)
    except ValueError as exc:
        raise ValueError("Invalid asset file path.") from exc
    if not path.is_file():
        raise FileNotFoundError("Asset file not found.")
    image_size = path.stat().st_size
    if image_size > _MAX_IMAGE_BYTES:
        raise ValueError(f"Image is too large to load into vision context: {image_size} bytes.")
    image_data = path.read_bytes()
    mime_type = _detect_image_mime(image_data) or str(asset.get("mime_type") or "") or mimetypes.guess_type(path.name)[0] or "image/jpeg"
    return {
        "base64": base64.b64encode(image_data).decode("ascii"),
        "mime_type": mime_type,
    }


def _detect_image_mime(image_data: bytes) -> str | None:
    if image_data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if image_data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(image_data) >= 12 and image_data.startswith(b"RIFF") and image_data[8:12] == b"WEBP":
        return "image/webp"
    return None


def _tool_message_command(content: str, tool_call_id: str) -> Command:
    return Command(
        update={
            "messages": [
                ToolMessage(
                    content,
                    tool_call_id=tool_call_id,
                    name="load_asset_from_library",
                )
            ]
        }
    )
