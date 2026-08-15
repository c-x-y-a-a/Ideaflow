from __future__ import annotations

import asyncio
import base64
import mimetypes
import re
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from langchain_core.messages import HumanMessage
from pydantic import BaseModel, Field

from app.gateway.deps import get_config
from app.gateway.asset_library.store import get_asset_library_store, make_id, utc_now_iso_z
from deerflow.config.app_config import AppConfig
from deerflow.models import create_chat_model
from deerflow.runtime.user_context import get_effective_user_id

router = APIRouter(prefix="/api/asset-library", tags=["asset-library"])

_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
_VIDEO_EXTENSIONS = {".mp4", ".mov", ".webm", ".m4v"}
_MAX_ASSET_BYTES = 500 * 1024 * 1024
_MAX_ANALYSIS_IMAGE_BYTES = 20 * 1024 * 1024
_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


class AssetResponse(BaseModel):
    id: str
    user_id: str
    title: str
    filename: str
    asset_type: str
    category: str = ""
    tags: list[str] = Field(default_factory=list)
    manual_description: str = ""
    ai_description: str = ""
    effective_description: str = ""
    description_source: str = "manual"
    analysis_status: str = "skipped"
    analysis_error: str = ""
    notes: str = ""
    mime_type: str
    size_bytes: int
    preview_url: str
    createdAt: str
    updatedAt: str


class AssetListResponse(BaseModel):
    items: list[AssetResponse]


class AssetAnalyzeResponse(BaseModel):
    asset: AssetResponse


@router.get("/assets", response_model=AssetListResponse)
async def list_assets(
    q: str | None = None,
    asset_type: str | None = Query(default=None, pattern="^(all|image|video)$"),
    category: str | None = None,
    tag: str | None = None,
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> AssetListResponse:
    user_id = get_effective_user_id()
    assets = await asyncio.to_thread(
        get_asset_library_store().list_assets,
        user_id,
        query=q,
        asset_type=asset_type,
        category=category,
        tag=tag,
        limit=limit,
        offset=offset,
    )
    return AssetListResponse(items=[AssetResponse(**asset) for asset in assets])


@router.post("/assets", response_model=AssetResponse)
async def upload_asset(
    file: Annotated[UploadFile, File()],
    title: Annotated[str, Form()] = "",
    category: Annotated[str, Form()] = "",
    tags: Annotated[str, Form()] = "",
    manual_description: Annotated[str, Form()] = "",
    notes: Annotated[str, Form()] = "",
) -> AssetResponse:
    user_id = get_effective_user_id()
    original_name = Path(file.filename or "asset").name
    extension = Path(original_name).suffix.lower()
    asset_type = _asset_type_for_upload(extension, file.content_type)
    if asset_type is None:
        raise HTTPException(status_code=422, detail="Only image and video assets are supported.")

    asset_id = make_id()
    safe_name = _safe_filename(original_name, fallback=f"{asset_id}{extension}")
    stored_filename = f"{asset_id}-{safe_name}"
    store = get_asset_library_store()
    files_dir = store.files_dir(user_id)
    files_dir.mkdir(parents=True, exist_ok=True)
    target = (files_dir / stored_filename).resolve()
    try:
        target.relative_to(files_dir.resolve())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid asset filename.") from exc

    size_bytes = await asyncio.to_thread(_write_upload_file, file, target)
    if size_bytes <= 0:
        target.unlink(missing_ok=True)
        raise HTTPException(status_code=422, detail="Uploaded asset is empty.")
    if size_bytes > _MAX_ASSET_BYTES:
        target.unlink(missing_ok=True)
        raise HTTPException(status_code=413, detail="Asset is too large. Keep uploads under 500 MB.")

    now = utc_now_iso_z()
    mime_type = file.content_type or mimetypes.guess_type(stored_filename)[0] or "application/octet-stream"
    clean_manual_description = _clean_description(manual_description)
    clean_notes = notes.strip()[:1000]
    asset = {
        "id": asset_id,
        "user_id": user_id,
        "title": _clean_title(title, original_name),
        "filename": original_name,
        "stored_filename": stored_filename,
        "asset_type": asset_type,
        "category": category.strip()[:80],
        "tags": _parse_tags(tags),
        "manual_description": clean_manual_description,
        "ai_description": "",
        "effective_description": clean_manual_description or clean_notes,
        "description_source": "manual" if clean_manual_description else "none",
        "analysis_status": "skipped",
        "analysis_error": "",
        "notes": clean_notes,
        "mime_type": mime_type,
        "size_bytes": size_bytes,
        "preview_url": f"/api/asset-library/assets/{asset_id}/file",
        "createdAt": now,
        "updatedAt": now,
    }
    saved = await asyncio.to_thread(store.add_asset, user_id, asset)
    return AssetResponse(**saved)


@router.post("/assets/{asset_id}/analyze", response_model=AssetAnalyzeResponse)
async def analyze_asset(asset_id: str, config: AppConfig = Depends(get_config)) -> AssetAnalyzeResponse:
    user_id = get_effective_user_id()
    store = get_asset_library_store()
    asset = await asyncio.to_thread(store.get_asset, user_id, asset_id)
    if asset is None:
        raise HTTPException(status_code=404, detail="Asset not found")
    if asset.get("asset_type") != "image":
        raise HTTPException(status_code=422, detail="AI description is currently supported for image assets only.")

    stored_filename = str(asset.get("stored_filename") or "")
    path = (store.files_dir(user_id) / stored_filename).resolve()
    try:
        path.relative_to(store.files_dir(user_id).resolve())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid asset path") from exc
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Asset file not found")
    if path.stat().st_size > _MAX_ANALYSIS_IMAGE_BYTES:
        updated = await asyncio.to_thread(
            store.update_asset,
            user_id,
            asset_id,
            {
                "analysis_status": "failed",
                "analysis_error": "Image is too large for AI description. Keep images under 20 MB.",
            },
        )
        raise HTTPException(status_code=413, detail=(updated or {}).get("analysis_error") or "Image is too large.")

    await asyncio.to_thread(
        store.update_asset,
        user_id,
        asset_id,
        {"analysis_status": "pending", "analysis_error": ""},
    )

    try:
        description = await _describe_image_with_vlm(path, str(asset.get("mime_type") or ""), config)
        manual_description = _clean_description(str(asset.get("manual_description") or ""))
        updates = {
            "ai_description": description,
            "effective_description": manual_description or description,
            "description_source": "manual" if manual_description else "ai",
            "analysis_status": "done",
            "analysis_error": "",
        }
        updated = await asyncio.to_thread(store.update_asset, user_id, asset_id, updates)
        if updated is None:
            raise HTTPException(status_code=404, detail="Asset not found")
        return AssetAnalyzeResponse(asset=AssetResponse(**updated))
    except HTTPException:
        raise
    except Exception as exc:
        updated = await asyncio.to_thread(
            store.update_asset,
            user_id,
            asset_id,
            {
                "analysis_status": "failed",
                "analysis_error": f"{type(exc).__name__}: {exc}"[:500],
            },
        )
        if updated is None:
            raise HTTPException(status_code=404, detail="Asset not found") from exc
        raise HTTPException(status_code=500, detail=f"AI description failed: {type(exc).__name__}: {exc}") from exc


@router.get("/assets/{asset_id}/file")
async def get_asset_file(asset_id: str) -> FileResponse:
    user_id = get_effective_user_id()
    store = get_asset_library_store()
    asset = await asyncio.to_thread(store.get_asset, user_id, asset_id)
    if asset is None:
        raise HTTPException(status_code=404, detail="Asset not found")

    stored_filename = str(asset.get("stored_filename") or "")
    path = (store.files_dir(user_id) / stored_filename).resolve()
    try:
        path.relative_to(store.files_dir(user_id).resolve())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid asset path") from exc
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Asset file not found")
    return FileResponse(
        path,
        media_type=str(asset.get("mime_type") or "application/octet-stream"),
        filename=str(asset.get("filename") or path.name),
    )


@router.delete("/assets/{asset_id}")
async def delete_asset(asset_id: str) -> dict[str, bool]:
    user_id = get_effective_user_id()
    store = get_asset_library_store()
    asset = await asyncio.to_thread(store.delete_asset, user_id, asset_id)
    if asset is None:
        raise HTTPException(status_code=404, detail="Asset not found")
    stored_filename = str(asset.get("stored_filename") or "")
    if stored_filename:
        path = (store.files_dir(user_id) / stored_filename).resolve()
        try:
            path.relative_to(store.files_dir(user_id).resolve())
            path.unlink(missing_ok=True)
        except (OSError, ValueError):
            pass
    return {"deleted": True}


def _asset_type_for_upload(extension: str, content_type: str | None) -> str | None:
    if extension in _IMAGE_EXTENSIONS:
        return "image"
    if extension in _VIDEO_EXTENSIONS:
        return "video"
    if content_type and content_type.startswith("image/"):
        return "image"
    if content_type and content_type.startswith("video/"):
        return "video"
    return None


def _safe_filename(filename: str, *, fallback: str) -> str:
    cleaned = _SAFE_FILENAME_RE.sub("-", filename).strip(".-")
    return cleaned[:120] or fallback


def _clean_title(title: str, filename: str) -> str:
    cleaned = " ".join((title or Path(filename).stem).split()).strip()
    return cleaned[:100] or "Untitled asset"


def _parse_tags(tags: str) -> list[str]:
    values = []
    seen = set()
    for tag in tags.split(","):
        cleaned = " ".join(tag.split()).strip()
        if cleaned and cleaned not in seen:
            values.append(cleaned[:40])
            seen.add(cleaned)
    return values[:12]


def _clean_description(value: str) -> str:
    return " ".join((value or "").split()).strip()[:1600]


def _choose_vision_model_name(config: AppConfig) -> str:
    for model in config.models:
        if getattr(model, "supports_vision", False):
            return model.name
    raise HTTPException(status_code=422, detail="No vision-capable model is configured. Enable supports_vision on a model in Settings/Config first.")


async def _describe_image_with_vlm(path: Path, mime_type: str, config: AppConfig) -> str:
    detected_mime = mime_type or mimetypes.guess_type(path.name)[0] or "image/jpeg"
    image_bytes = await asyncio.to_thread(path.read_bytes)
    image_b64 = base64.b64encode(image_bytes).decode("ascii")
    model = create_chat_model(
        name=_choose_vision_model_name(config),
        thinking_enabled=False,
        app_config=config,
        attach_tracing=False,
    )
    response = await model.ainvoke(
        [
            HumanMessage(
                content=[
                    {
                        "type": "text",
                        "text": (
                            "请为这张创作素材图片生成一段给视频/图片生成 agent 使用的中文描述。"
                            "要求：客观描述主体、场景、构图、视角、风格、光线、颜色、可作为哪类素材使用；"
                            "不要编造看不见的信息；控制在 200 字以内。"
                        ),
                    },
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{detected_mime};base64,{image_b64}"},
                    },
                ]
            )
        ]
    )
    content = response.content
    if isinstance(content, str):
        description = content
    elif isinstance(content, list):
        parts = []
        for part in content:
            if isinstance(part, str):
                parts.append(part)
            elif isinstance(part, dict) and isinstance(part.get("text"), str):
                parts.append(part["text"])
        description = "\n".join(parts)
    else:
        description = str(content)
    cleaned = _clean_description(description)
    if not cleaned:
        raise ValueError("Vision model returned an empty description.")
    return cleaned


def _write_upload_file(file: UploadFile, target: Path) -> int:
    size = 0
    with target.open("wb") as handle:
        while True:
            chunk = file.file.read(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            if size > _MAX_ASSET_BYTES:
                break
            handle.write(chunk)
    return size
