from __future__ import annotations

import json
from typing import Annotated, Any

from langchain.tools import InjectedToolCallId, tool
from langchain_core.messages import ToolMessage
from langgraph.types import Command

from app.gateway.asset_library.store import get_asset_library_store
from deerflow.runtime.user_context import resolve_runtime_user_id
from deerflow.tools.types import Runtime

_MAX_REFERENCE_ASSETS = 6
_MAX_DESCRIPTION_CHARS = 500


@tool("prepare_image_generation", parse_docstring=True)
def prepare_image_generation_tool(
    runtime: Runtime,
    prompt: str,
    tool_call_id: Annotated[str, InjectedToolCallId],
    aspect_ratio: str = "1:1",
    count: int = 1,
    reference_asset_ids: list[str] | None = None,
    style_preset: str | None = None,
    negative_prompt: str | None = None,
) -> Command:
    """Prepare an image-generation plan with asset-library references for user confirmation.

    Use this tool after searching/listing the asset library and choosing the
    exact assets that should guide image generation. This tool does not call the
    image generation API. It returns a structured confirmation payload that the
    chat UI can render with asset thumbnails and settings.

    Required workflow:
    1. Search/list the asset library when the user wants to use existing assets.
    2. Call this tool with the final prompt and selected reference_asset_ids.
    3. Immediately call `ask_clarification` with clarification_type="risk_confirmation"
       and options ["确认生成", "取消"] so the user can approve or change the plan.
    4. Only after the user confirms, call `generate_image_from_assets` with the
       same prompt, aspect_ratio, count, style settings, and reference_asset_ids.

    Args:
        prompt: Final image generation prompt to show for confirmation.
        aspect_ratio: Desired image aspect ratio, such as "1:1", "16:9", "9:16", "4:3", or "3:4".
        count: Number of images to generate after confirmation.
        reference_asset_ids: Exact asset ids selected from the asset library.
        style_preset: Optional style direction.
        negative_prompt: Optional unwanted elements to avoid.
    """
    try:
        user_id = resolve_runtime_user_id(runtime)
        reference_assets = _load_reference_assets(user_id, reference_asset_ids)
        payload = {
            "type": "image_generation_confirmation",
            "prompt": prompt.strip(),
            "aspect_ratio": (aspect_ratio or "1:1").strip() or "1:1",
            "count": max(1, min(int(count), 4)),
            "style_preset": (style_preset or "").strip(),
            "negative_prompt": (negative_prompt or "").strip(),
            "reference_assets": reference_assets,
            "next_step": (
                "Ask the user to confirm with ask_clarification before calling "
                "generate_image_from_assets. Reuse these same settings after confirmation."
            ),
        }
        return Command(
            update={
                "messages": [
                    ToolMessage(
                        json.dumps(payload, ensure_ascii=False),
                        tool_call_id=tool_call_id,
                        name="prepare_image_generation",
                        additional_kwargs=payload,
                    )
                ]
            }
        )
    except Exception as exc:
        return Command(
            update={
                "messages": [
                    ToolMessage(
                        f"Error: {type(exc).__name__}: {exc}",
                        tool_call_id=tool_call_id,
                        name="prepare_image_generation",
                    )
                ]
            }
        )


def _load_reference_assets(user_id: str, asset_ids: list[str] | None) -> list[dict[str, Any]]:
    if not asset_ids:
        return []

    store = get_asset_library_store()
    assets: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw_asset_id in asset_ids[:_MAX_REFERENCE_ASSETS]:
        asset_id = str(raw_asset_id or "").strip()
        if not asset_id or asset_id in seen:
            continue
        seen.add(asset_id)
        asset = store.get_asset(user_id, asset_id)
        if asset is None:
            assets.append(
                {
                    "asset_id": asset_id,
                    "missing": True,
                    "title": "Asset not found",
                    "asset_type": "",
                    "preview_url": "",
                    "description": "",
                    "category": "",
                    "tags": [],
                }
            )
            continue
        assets.append(_format_reference_asset(asset))
    return assets


def _format_reference_asset(asset: dict[str, Any]) -> dict[str, Any]:
    description = (
        str(asset.get("effective_description") or "").strip()
        or str(asset.get("manual_description") or "").strip()
        or str(asset.get("ai_description") or "").strip()
        or str(asset.get("notes") or "").strip()
    )
    return {
        "asset_id": asset.get("id"),
        "missing": False,
        "title": asset.get("title") or asset.get("filename") or "Untitled asset",
        "asset_type": asset.get("asset_type") or "",
        "preview_url": asset.get("preview_url") or "",
        "description": _clip(description),
        "category": asset.get("category") or "",
        "tags": asset.get("tags") or [],
    }


def _clip(value: str) -> str:
    cleaned = " ".join(value.split())
    if len(cleaned) <= _MAX_DESCRIPTION_CHARS:
        return cleaned
    return f"{cleaned[: _MAX_DESCRIPTION_CHARS - 1]}..."
