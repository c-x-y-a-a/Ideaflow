from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query
from pydantic import BaseModel, Field

from app.gateway.creative_library.ingest import run_import_job, validate_video_url
from app.gateway.creative_library.ragflow import RagflowError, get_ragflow_client, ragflow_dataset_name
from app.gateway.creative_library.store import DEFAULT_LIBRARY_ID, get_creative_library_store
from deerflow.runtime.user_context import get_effective_user_id

router = APIRouter(prefix="/api/creative-library", tags=["creative-library"])


class ImportUrlRequest(BaseModel):
    url: str = Field(..., min_length=1)
    library_id: str | None = None
    download_video: bool = True
    process_now: bool = False
    tags: list[str] = Field(default_factory=list)
    notes: str | None = None


class CreateLibraryRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    description: str = Field(default="", max_length=500)
    knowledge_backend: str = Field(default="local", pattern="^(local|ragflow|fastgpt)$")
    external_dataset_id: str | None = Field(default=None, max_length=200)
    enabled: bool = True


class SearchRequest(BaseModel):
    query: str = Field(default="", description="Search text")
    library_id: str | None = None
    tags: list[str] = Field(default_factory=list)
    limit: int = Field(default=10, ge=1, le=50)


class LibraryResponse(BaseModel):
    id: str
    user_id: str
    name: str
    description: str = ""
    enabled: bool = True
    external: dict[str, Any] = Field(default_factory=dict)
    createdAt: str
    updatedAt: str


class LibraryListResponse(BaseModel):
    items: list[LibraryResponse]


class JobResponse(BaseModel):
    id: str
    user_id: str
    idea_id: str | None = None
    library_id: str = DEFAULT_LIBRARY_ID
    source_url: str
    status: str
    stage: str
    error: str | None = None
    tags: list[str] = Field(default_factory=list)
    notes: str | None = None
    createdAt: str
    updatedAt: str
    completedAt: str | None = None


class ImportUrlResponse(BaseModel):
    job: JobResponse


class IdeaSummary(BaseModel):
    id: str
    user_id: str
    library_id: str = DEFAULT_LIBRARY_ID
    source_url: str
    platform: str
    title: str
    summary: str
    hook: str
    pain_point: str
    viral_points: list[str]
    script_structure: list[str]
    visual_style: str
    audio_style: str
    target_audience: str
    replicable_template: str
    tags: list[str]
    status: str
    analysis: dict[str, Any]
    external: dict[str, Any] = Field(default_factory=dict)
    asset_dir: str
    createdAt: str
    updatedAt: str


class IdeaDetail(IdeaSummary):
    chunks: list[dict[str, Any]] = Field(default_factory=list)
    assets: list[dict[str, Any]] = Field(default_factory=list)


class IdeaListResponse(BaseModel):
    items: list[IdeaSummary]


class SearchResult(BaseModel):
    score: int
    idea: IdeaSummary
    matched_chunks: list[dict[str, Any]]


class SearchResponse(BaseModel):
    items: list[SearchResult]


@router.post("/import-url", response_model=ImportUrlResponse)
async def import_creative_url(body: ImportUrlRequest, background_tasks: BackgroundTasks) -> ImportUrlResponse:
    try:
        source_url = validate_video_url(body.url)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    user_id = get_effective_user_id()
    store = get_creative_library_store()
    library_id = body.library_id or DEFAULT_LIBRARY_ID
    exists = await asyncio.to_thread(store.library_exists, user_id, library_id)
    if not exists:
        raise HTTPException(status_code=404, detail="Creative library not found")
    tags = [tag.strip() for tag in body.tags if tag.strip()]
    notes = body.notes.strip() if body.notes else None
    job = await asyncio.to_thread(
        store.create_job,
        user_id,
        source_url,
        library_id=library_id,
        tags=tags,
        notes=notes,
    )
    if body.process_now:
        job = await asyncio.to_thread(run_import_job, user_id, job["id"], store=store, download_video=body.download_video)
    else:
        background_tasks.add_task(run_import_job, user_id, job["id"], store=store, download_video=body.download_video)
    return ImportUrlResponse(job=JobResponse(**job))


@router.get("/libraries", response_model=LibraryListResponse)
async def list_creative_libraries() -> LibraryListResponse:
    user_id = get_effective_user_id()
    libraries = await asyncio.to_thread(get_creative_library_store().list_libraries, user_id)
    return LibraryListResponse(items=[LibraryResponse(**library) for library in libraries])


@router.post("/libraries", response_model=LibraryResponse)
async def create_creative_library(body: CreateLibraryRequest) -> LibraryResponse:
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Creative library name is required")
    if body.knowledge_backend == "fastgpt" and not (body.external_dataset_id or "").strip():
        raise HTTPException(
            status_code=422,
            detail="FastGPT dataset id is required when using FastGPT.",
        )
    user_id = get_effective_user_id()
    store = get_creative_library_store()
    library = await asyncio.to_thread(
        store.create_library,
        user_id,
        name=name,
        description=body.description,
    )
    if body.enabled is not True:
        updated = await asyncio.to_thread(
            store.update_library,
            user_id,
            library["id"],
            {"enabled": bool(body.enabled)},
        )
        library = updated if updated is not None else library
    if body.knowledge_backend == "ragflow":
        library = await _link_ragflow_library(store, user_id=user_id, library=library)
    if body.knowledge_backend == "fastgpt":
        library = await _link_existing_fastgpt_library(
            store,
            user_id=user_id,
            library=library,
            dataset_id=body.external_dataset_id,
        )
    return LibraryResponse(**library)


@router.delete("/libraries/{library_id}")
async def delete_creative_library(library_id: str) -> dict[str, bool]:
    user_id = get_effective_user_id()
    deleted = await asyncio.to_thread(get_creative_library_store().delete_library, user_id, library_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Knowledge base connection not found or cannot be deleted")
    return {"deleted": True}


async def _link_ragflow_library(store: Any, *, user_id: str, library: dict[str, Any]) -> dict[str, Any]:
    client = get_ragflow_client(user_id)
    if client is None:
        return await _mark_library_external_failed(
            store,
            user_id=user_id,
            library=library,
            provider="ragflow",
            error="RAGFlow is not configured. Configure it in Settings first.",
        )
    try:
        dataset_id = await asyncio.to_thread(
            client.create_dataset,
            name=ragflow_dataset_name(user_id=user_id, library_id=library["id"], name=library["name"]),
            description=library.get("description") or "",
        )
        synced = await asyncio.to_thread(
            store.update_library,
            user_id,
            library["id"],
            {
                "external": {
                    "provider": "ragflow",
                    "dataset_id": dataset_id,
                    "status": "synced",
                    "error": None,
                    "syncedAt": library.get("updatedAt"),
                }
            },
        )
        return synced if synced is not None else library
    except RagflowError as exc:
        return await _mark_library_external_failed(
            store,
            user_id=user_id,
            library=library,
            provider="ragflow",
            error=str(exc),
        )


async def _link_existing_fastgpt_library(
    store: Any,
    *,
    user_id: str,
    library: dict[str, Any],
    dataset_id: str | None,
) -> dict[str, Any]:
    trimmed_dataset_id = (dataset_id or "").strip()
    if not trimmed_dataset_id:
        raise HTTPException(
            status_code=422,
            detail="FastGPT dataset id is required when using FastGPT.",
        )
    linked = await asyncio.to_thread(
        store.update_library,
        user_id,
        library["id"],
        {
            "external": {
                "provider": "fastgpt",
                "dataset_id": trimmed_dataset_id,
                "status": "synced",
                "error": None,
                "source": "existing_dataset",
                "syncedAt": library.get("updatedAt"),
            }
        },
    )
    return linked if linked is not None else library


async def _mark_library_external_failed(
    store: Any,
    *,
    user_id: str,
    library: dict[str, Any],
    provider: str,
    error: str,
) -> dict[str, Any]:
    failed = await asyncio.to_thread(
        store.update_library,
        user_id,
        library["id"],
        {
            "external": {
                "provider": provider,
                "status": "failed",
                "error": error,
                "syncedAt": library.get("updatedAt"),
            }
        },
    )
    return failed if failed is not None else library


@router.get("/jobs/{job_id}", response_model=JobResponse)
async def get_creative_job(job_id: str) -> JobResponse:
    user_id = get_effective_user_id()
    job = await asyncio.to_thread(get_creative_library_store().get_job, user_id, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Creative import job not found")
    return JobResponse(**job)


@router.get("/ideas", response_model=IdeaListResponse)
async def list_creative_ideas(
    library_id: str | None = None,
    q: str | None = None,
    tag: str | None = None,
    status: str | None = None,
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> IdeaListResponse:
    user_id = get_effective_user_id()
    ideas = await asyncio.to_thread(
        get_creative_library_store().list_ideas,
        user_id,
        library_id=library_id,
        query=q,
        tag=tag,
        status=status,
        limit=limit,
        offset=offset,
    )
    return IdeaListResponse(items=[IdeaSummary(**idea) for idea in ideas])


@router.get("/ideas/{idea_id}", response_model=IdeaDetail)
async def get_creative_idea(idea_id: str) -> IdeaDetail:
    user_id = get_effective_user_id()
    idea = await asyncio.to_thread(get_creative_library_store().get_idea, user_id, idea_id)
    if idea is None:
        raise HTTPException(status_code=404, detail="Creative idea not found")
    return IdeaDetail(**idea)


@router.post("/search", response_model=SearchResponse)
async def search_creative_ideas(body: SearchRequest) -> SearchResponse:
    user_id = get_effective_user_id()
    results = await asyncio.to_thread(
        get_creative_library_store().search,
        user_id,
        query=body.query,
        library_id=body.library_id,
        tags=body.tags,
        limit=body.limit,
    )
    return SearchResponse(items=[SearchResult(**item) for item in results])


@router.delete("/ideas/{idea_id}")
async def delete_creative_idea(idea_id: str) -> dict[str, bool]:
    user_id = get_effective_user_id()
    deleted = await asyncio.to_thread(get_creative_library_store().delete_idea, user_id, idea_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Creative idea not found")
    return {"deleted": True}
