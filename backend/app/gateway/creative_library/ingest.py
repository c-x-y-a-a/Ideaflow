from __future__ import annotations

import hashlib
import json
import logging
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

import httpx

from app.gateway.creative_library.fastgpt import FastgptError, get_fastgpt_client
from app.gateway.creative_library.ragflow import RagflowError, get_ragflow_client, render_idea_markdown
from app.gateway.creative_library.store import CreativeLibraryStore, DEFAULT_LIBRARY_ID, make_id, utc_now_iso_z

logger = logging.getLogger(__name__)

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".webm", ".avi", ".mkv"}


@dataclass(frozen=True)
class DownloadResult:
    video_path: Path | None
    metadata: dict
    error: str | None = None


def validate_video_url(source_url: str) -> str:
    parsed = urlparse(source_url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("Only http(s) video URLs are supported.")
    return source_url.strip()


def detect_platform(source_url: str) -> str:
    host = urlparse(source_url).netloc.lower()
    if "douyin" in host:
        return "douyin"
    if "bilibili" in host or "b23.tv" in host:
        return "bilibili"
    if "xiaohongshu" in host or "xhslink" in host:
        return "xiaohongshu"
    if "youtube" in host or "youtu.be" in host:
        return "youtube"
    if "tiktok" in host:
        return "tiktok"
    return host.removeprefix("www.") or "unknown"


def run_import_job(user_id: str, job_id: str, *, store: CreativeLibraryStore | None = None, download_video: bool = True) -> dict | None:
    store = store or CreativeLibraryStore()
    job = store.get_job(user_id, job_id)
    if job is None:
        return None

    try:
        source_url = validate_video_url(str(job["source_url"]))
    except ValueError as exc:
        return store.update_job(user_id, job_id, {"status": "failed", "stage": "validation", "error": str(exc)})

    store.update_job(user_id, job_id, {"status": "running", "stage": "downloading", "error": None})
    asset_dir = store.user_asset_dir(user_id, job_id)
    asset_dir.mkdir(parents=True, exist_ok=True)

    download = DownloadResult(video_path=None, metadata={}, error="Video download skipped.")
    if download_video:
        download = best_effort_download(source_url, asset_dir)

    store.update_job(user_id, job_id, {"status": "running", "stage": "analyzing"})
    platform = detect_platform(source_url)
    analysis = analyze_creative(source_url, platform=platform, download=download)
    request_tags = [str(tag).strip() for tag in (job.get("tags") or []) if str(tag).strip()]
    request_notes = str(job.get("notes") or "").strip()
    idea_id = make_id("creative-idea")
    now = utc_now_iso_z()
    idea = {
        "id": idea_id,
        "user_id": user_id,
        "library_id": job.get("library_id") or DEFAULT_LIBRARY_ID,
        "source_url": source_url,
        "platform": platform,
        "title": analysis["title"],
        "summary": analysis["summary"],
        "hook": analysis["hook"],
        "pain_point": analysis["pain_point"],
        "viral_points": analysis["viral_points"],
        "script_structure": analysis["script_structure"],
        "visual_style": analysis["visual_style"],
        "audio_style": analysis["audio_style"],
        "target_audience": analysis["target_audience"],
        "replicable_template": analysis["replicable_template"],
        "tags": sorted({*analysis["tags"], *request_tags}),
        "status": "ready" if not download.error else "ready_with_warnings",
        "analysis": {
            "method": "heuristic",
            "download_metadata": download.metadata,
            "download_error": download.error,
            "notes": request_notes,
        },
        "asset_dir": str(asset_dir),
        "createdAt": now,
        "updatedAt": now,
    }
    assets = []
    if download.video_path is not None:
        assets.append(
            {
                "id": make_id("creative-asset"),
                "idea_id": idea_id,
                "user_id": user_id,
                "kind": "video",
                "path": str(download.video_path),
                "metadata": download.metadata,
                "createdAt": now,
            }
        )

    chunks = build_chunks(user_id=user_id, idea_id=idea_id, idea=idea)
    store.add_idea_bundle(user_id, idea=idea, chunks=chunks, assets=assets)
    sync_idea_to_external_knowledge_base(store, user_id=user_id, idea_id=idea_id, chunks=chunks)
    stage = "completed_with_warnings" if download.error else "completed"
    return store.update_job(user_id, job_id, {"status": "completed", "stage": stage, "idea_id": idea_id, "error": download.error})


def sync_idea_to_external_knowledge_base(
    store: CreativeLibraryStore,
    *,
    user_id: str,
    idea_id: str,
    chunks: list[dict],
) -> None:
    idea = store.get_idea(user_id, idea_id)
    if idea is None:
        return
    library_id = str(idea.get("library_id") or DEFAULT_LIBRARY_ID)
    library = next((item for item in store.list_libraries(user_id) if item.get("id") == library_id), None)
    external = library.get("external") if isinstance(library, dict) else None
    provider = external.get("provider") if isinstance(external, dict) else None
    if provider == "ragflow":
        _sync_idea_to_ragflow(store, user_id=user_id, idea_id=idea_id, idea=idea, chunks=chunks, external=external)
        return
    if provider == "fastgpt":
        _sync_idea_to_fastgpt(store, user_id=user_id, idea_id=idea_id, idea=idea, chunks=chunks, external=external)
        return


def _sync_idea_to_ragflow(
    store: CreativeLibraryStore,
    *,
    user_id: str,
    idea_id: str,
    idea: dict,
    chunks: list[dict],
    external: dict,
) -> None:
    client = get_ragflow_client(user_id)
    if client is None:
        return
    dataset_id = external.get("dataset_id") if isinstance(external, dict) else None
    if not dataset_id:
        store.update_idea(
            user_id,
            idea_id,
            {
                "external": {
                    "provider": "ragflow",
                    "status": "skipped",
                    "error": "Creative library is not linked to a RAGFlow dataset.",
                    "syncedAt": utc_now_iso_z(),
                }
            },
        )
        return

    try:
        document_ids = client.upload_text_document(
            dataset_id=str(dataset_id),
            filename=str(idea.get("id") or "creative-idea"),
            content=render_idea_markdown(idea, chunks),
        )
        client.parse_documents(dataset_id=str(dataset_id), document_ids=document_ids)
        store.update_idea(
            user_id,
            idea_id,
            {
                "external": {
                    "provider": "ragflow",
                    "dataset_id": dataset_id,
                    "document_ids": document_ids,
                    "status": "synced",
                    "error": None,
                    "syncedAt": utc_now_iso_z(),
                }
            },
        )
    except RagflowError as exc:
        logger.warning("Failed to sync creative idea to RAGFlow", exc_info=True)
        store.update_idea(
            user_id,
            idea_id,
            {
                "external": {
                    "provider": "ragflow",
                    "dataset_id": dataset_id,
                    "status": "failed",
                    "error": str(exc),
                    "syncedAt": utc_now_iso_z(),
                }
            },
        )


def _sync_idea_to_fastgpt(
    store: CreativeLibraryStore,
    *,
    user_id: str,
    idea_id: str,
    idea: dict,
    chunks: list[dict],
    external: dict,
) -> None:
    client = get_fastgpt_client(user_id)
    if client is None:
        return
    dataset_id = external.get("dataset_id") if isinstance(external, dict) else None
    if not dataset_id:
        store.update_idea(
            user_id,
            idea_id,
            {
                "external": {
                    "provider": "fastgpt",
                    "status": "skipped",
                    "error": "Creative library is not linked to a FastGPT dataset.",
                    "syncedAt": utc_now_iso_z(),
                }
            },
        )
        return

    try:
        collection_id = client.upload_text_collection(
            dataset_id=str(dataset_id),
            name=str(idea.get("title") or idea.get("id") or "creative-idea"),
            content=render_idea_markdown(idea, chunks),
            metadata={
                "source_url": idea.get("source_url") or "",
                "platform": idea.get("platform") or "",
                "tags": idea.get("tags") or [],
            },
        )
        store.update_idea(
            user_id,
            idea_id,
            {
                "external": {
                    "provider": "fastgpt",
                    "dataset_id": dataset_id,
                    "collection_id": collection_id,
                    "status": "synced",
                    "error": None,
                    "syncedAt": utc_now_iso_z(),
                }
            },
        )
    except FastgptError as exc:
        logger.warning("Failed to sync creative idea to FastGPT", exc_info=True)
        store.update_idea(
            user_id,
            idea_id,
            {
                "external": {
                    "provider": "fastgpt",
                    "dataset_id": dataset_id,
                    "status": "failed",
                    "error": str(exc),
                    "syncedAt": utc_now_iso_z(),
                }
            },
        )


def best_effort_download(source_url: str, output_dir: Path) -> DownloadResult:
    direct = _download_direct_video(source_url, output_dir)
    if direct.video_path is not None:
        return direct
    ytdlp = _download_with_ytdlp(source_url, output_dir)
    if ytdlp.video_path is not None:
        return ytdlp
    errors = [error for error in (direct.error, ytdlp.error) if error]
    return DownloadResult(video_path=None, metadata={"source_url": source_url}, error="; ".join(errors) or "No downloader could fetch this URL.")


def _download_direct_video(source_url: str, output_dir: Path) -> DownloadResult:
    parsed = urlparse(source_url)
    ext = Path(parsed.path).suffix.lower()
    if ext and ext not in VIDEO_EXTENSIONS:
        return DownloadResult(video_path=None, metadata={}, error=f"Direct downloader skipped non-video extension: {ext}")

    filename = f"source{ext if ext in VIDEO_EXTENSIONS else '.mp4'}"
    output_path = output_dir / filename
    headers = {"User-Agent": USER_AGENT, "Referer": f"{parsed.scheme}://{parsed.netloc}/"}

    try:
        with httpx.stream("GET", source_url, headers=headers, timeout=httpx.Timeout(120.0, connect=15.0), follow_redirects=True) as response:
            content_type = response.headers.get("content-type", "")
            if not ext and "video" not in content_type.lower() and "octet-stream" not in content_type.lower():
                return DownloadResult(video_path=None, metadata={"content_type": content_type}, error=f"Direct downloader skipped content type: {content_type or 'unknown'}")
            response.raise_for_status()
            with output_path.open("wb") as file:
                for chunk in response.iter_bytes():
                    if chunk:
                        file.write(chunk)
        if output_path.stat().st_size == 0:
            output_path.unlink(missing_ok=True)
            return DownloadResult(video_path=None, metadata={}, error="Direct downloader produced an empty file.")
        metadata = {
            "source_url": source_url,
            "downloader": "direct",
            "video_path": str(output_path),
            "size_bytes": output_path.stat().st_size,
            "duration_seconds": probe_video_duration_seconds(output_path),
        }
        _write_metadata(output_dir, metadata)
        return DownloadResult(video_path=output_path, metadata=metadata)
    except Exception as exc:  # noqa: BLE001 - downloader boundary: persist failure for the job
        try:
            output_path.unlink(missing_ok=True)
        except OSError:
            logger.debug("Failed to remove partial direct download", exc_info=True)
        return DownloadResult(video_path=None, metadata={}, error=f"Direct downloader failed: {exc}")


def _download_with_ytdlp(source_url: str, output_dir: Path) -> DownloadResult:
    executable = shutil.which("yt-dlp")
    if not executable:
        return DownloadResult(video_path=None, metadata={}, error="yt-dlp is not installed.")

    output_template = str(output_dir / "source.%(ext)s")
    command = [
        executable,
        "--no-playlist",
        "--write-info-json",
        "--paths",
        str(output_dir),
        "-o",
        output_template,
        source_url,
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=600)
    except Exception as exc:  # noqa: BLE001 - downloader boundary
        return DownloadResult(video_path=None, metadata={}, error=f"yt-dlp failed to start: {exc}")
    if result.returncode != 0:
        message = (result.stderr or result.stdout).strip()
        return DownloadResult(video_path=None, metadata={}, error=f"yt-dlp failed: {message[:500]}")

    video_path = _find_downloaded_video(output_dir)
    if video_path is None:
        return DownloadResult(video_path=None, metadata={}, error="yt-dlp completed but no video file was found.")

    metadata = _read_ytdlp_metadata(output_dir)
    metadata.update(
        {
            "source_url": source_url,
            "downloader": "yt-dlp",
            "video_path": str(video_path),
            "size_bytes": video_path.stat().st_size,
            "duration_seconds": probe_video_duration_seconds(video_path),
        }
    )
    _write_metadata(output_dir, metadata)
    return DownloadResult(video_path=video_path, metadata=metadata)


def analyze_creative(source_url: str, *, platform: str, download: DownloadResult) -> dict:
    metadata = download.metadata or {}
    title = _clean_title(str(metadata.get("title") or metadata.get("fulltitle") or "")) or _title_from_url(source_url)
    platform_label = platform if platform != "unknown" else "video platform"
    duration = metadata.get("duration_seconds") or metadata.get("duration")
    duration_text = f"{duration} seconds" if duration else "unknown length"
    tags = sorted({platform, "video", "creative-reference", *(_tags_from_title(title))})
    if download.error:
        tags.append("download-warning")

    return {
        "title": title,
        "summary": f"A {platform_label} reference video ({duration_text}) saved for creative analysis. MVP analysis is heuristic; configure a VLM provider for frame-level insight.",
        "hook": "Lead with the strongest visible result, contrast, or promise from the first few seconds.",
        "pain_point": "The source likely works by making a viewer problem concrete before offering a fast payoff.",
        "viral_points": [
            "clear opening hook",
            "compressed before/after contrast",
            "repeatable short-video structure",
        ],
        "script_structure": [
            "0-3s: result or conflict first",
            "3-8s: explain the situation in one simple sentence",
            "8-20s: show proof, steps, or transformation",
            "final: invite save, comment, or next action",
        ],
        "visual_style": "Use fast cuts, readable captions, and one visual focus per shot until VLM analysis is connected.",
        "audio_style": "Keep narration direct and rhythm aligned to visual changes.",
        "target_audience": "Viewers interested in the topic implied by the source URL/title.",
        "replicable_template": "Start with a high-stakes claim, show a specific example, then turn the pattern into an actionable takeaway.",
        "tags": tags,
    }


def build_chunks(*, user_id: str, idea_id: str, idea: dict) -> list[dict]:
    now = utc_now_iso_z()
    sections = [
        ("summary", idea.get("summary")),
        ("hook", idea.get("hook")),
        ("viral_points", "\n".join(idea.get("viral_points") or [])),
        ("script_structure", "\n".join(idea.get("script_structure") or [])),
        ("replicable_template", idea.get("replicable_template")),
    ]
    chunks = []
    for section, content in sections:
        if not content:
            continue
        chunks.append(
            {
                "id": make_id("creative-chunk"),
                "idea_id": idea_id,
                "user_id": user_id,
                "library_id": idea.get("library_id") or DEFAULT_LIBRARY_ID,
                "content": str(content),
                "metadata": {
                    "section": section,
                    "library_id": idea.get("library_id"),
                    "source_url": idea.get("source_url"),
                    "platform": idea.get("platform"),
                    "tags": idea.get("tags") or [],
                },
                "embedding": None,
                "createdAt": now,
            }
        )
    return chunks


def probe_video_duration_seconds(video_path: Path) -> float | None:
    if shutil.which("ffprobe") is None:
        return None
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(video_path)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if result.returncode != 0:
        return None
    try:
        return round(float(result.stdout.strip()), 2)
    except ValueError:
        return None


def _find_downloaded_video(output_dir: Path) -> Path | None:
    candidates = [path for path in output_dir.iterdir() if path.is_file() and path.suffix.lower() in VIDEO_EXTENSIONS]
    if not candidates:
        return None
    return max(candidates, key=lambda path: path.stat().st_size)


def _read_ytdlp_metadata(output_dir: Path) -> dict:
    for path in output_dir.glob("*.info.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (json.JSONDecodeError, OSError):
            return {}
    return {}


def _write_metadata(output_dir: Path, metadata: dict) -> None:
    (output_dir / "metadata.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")


def _title_from_url(source_url: str) -> str:
    parsed = urlparse(source_url)
    path = parsed.path.strip("/").split("/")[-1]
    if path:
        path = re.sub(r"[-_]+", " ", Path(path).stem).strip()
    if path:
        return path[:120]
    digest = hashlib.sha1(source_url.encode("utf-8"), usedforsecurity=False).hexdigest()[:8]
    return f"Creative reference {digest}"


def _clean_title(title: str) -> str | None:
    cleaned = re.sub(r"\s+", " ", title).strip()
    return cleaned[:160] if cleaned else None


def _tags_from_title(title: str) -> list[str]:
    lowered = title.casefold()
    tags = []
    keyword_tags = {
        "ai": "ai",
        "agent": "agent",
        "教程": "tutorial",
        "教学": "tutorial",
        "测评": "review",
        "创业": "startup",
        "营销": "marketing",
    }
    for keyword, tag in keyword_tags.items():
        if keyword in lowered:
            tags.append(tag)
    return tags
