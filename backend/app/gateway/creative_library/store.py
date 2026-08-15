from __future__ import annotations

import json
import threading
import uuid
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from deerflow.config.paths import get_paths, make_safe_user_id

DEFAULT_LIBRARY_ID = "creative-library-default"


def utc_now_iso_z() -> str:
    return datetime.now(UTC).isoformat().removesuffix("+00:00") + "Z"


def make_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex}"


def create_empty_store() -> dict[str, Any]:
    now = utc_now_iso_z()
    return {
        "version": "1.0",
        "lastUpdated": now,
        "libraries": [
            {
                "id": DEFAULT_LIBRARY_ID,
                "user_id": "system",
                "name": "Default",
                "description": "",
                "enabled": True,
                "createdAt": now,
                "updatedAt": now,
            }
        ],
        "ideas": [],
        "jobs": [],
        "chunks": [],
        "assets": [],
    }


class CreativeLibraryStore:
    """Small JSON-backed creative-library store.

    This keeps the MVP independent from database migrations. The public API is
    intentionally repository-shaped so it can later be backed by SQL/pgvector.
    """

    def __init__(self, base_dir: Path | None = None) -> None:
        self._base_dir = base_dir
        self._lock = threading.RLock()

    def _user_dir(self, user_id: str) -> Path:
        safe_user_id = make_safe_user_id(user_id)
        if self._base_dir is not None:
            return self._base_dir / "users" / safe_user_id / "creative-library"
        return get_paths().user_dir(safe_user_id) / "creative-library"

    def user_asset_dir(self, user_id: str, job_id: str) -> Path:
        return self._user_dir(user_id) / "assets" / job_id

    def _store_path(self, user_id: str) -> Path:
        return self._user_dir(user_id) / "store.json"

    def load(self, user_id: str) -> dict[str, Any]:
        path = self._store_path(user_id)
        with self._lock:
            if not path.exists():
                return create_empty_store()
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                return create_empty_store()
            store = create_empty_store()
            store.update(data if isinstance(data, dict) else {})
            for key in ("libraries", "ideas", "jobs", "chunks", "assets"):
                if not isinstance(store.get(key), list):
                    store[key] = []
            self._migrate_store(store, user_id)
            return store

    def save(self, user_id: str, data: dict[str, Any]) -> dict[str, Any]:
        path = self._store_path(user_id)
        with self._lock:
            path.parent.mkdir(parents=True, exist_ok=True)
            next_data = deepcopy(data)
            next_data["lastUpdated"] = utc_now_iso_z()
            tmp = path.with_suffix(f".{uuid.uuid4().hex}.tmp")
            tmp.write_text(json.dumps(next_data, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(path)
            return next_data

    def _migrate_store(self, store: dict[str, Any], user_id: str) -> None:
        now = utc_now_iso_z()
        if not store["libraries"]:
            store["libraries"].append(
                {
                    "id": DEFAULT_LIBRARY_ID,
                    "user_id": user_id,
                    "name": "Default",
                    "description": "",
                    "createdAt": now,
                    "updatedAt": now,
                }
            )
        for library in store["libraries"]:
            library.setdefault("user_id", user_id)
            library.setdefault("description", "")
            library.setdefault("enabled", True)
            library.setdefault("external", {})
            library.setdefault("createdAt", now)
            library.setdefault("updatedAt", now)
        if not any(library.get("id") == DEFAULT_LIBRARY_ID for library in store["libraries"]):
            store["libraries"].insert(
                0,
                {
                    "id": DEFAULT_LIBRARY_ID,
                    "user_id": user_id,
                    "name": "Default",
                    "description": "",
                    "enabled": True,
                    "external": {},
                    "createdAt": now,
                    "updatedAt": now,
                },
            )
        for idea in store["ideas"]:
            idea.setdefault("library_id", DEFAULT_LIBRARY_ID)
        for job in store["jobs"]:
            job.setdefault("library_id", DEFAULT_LIBRARY_ID)
        for chunk in store["chunks"]:
            chunk.setdefault("library_id", DEFAULT_LIBRARY_ID)
            metadata = chunk.get("metadata")
            if isinstance(metadata, dict):
                metadata.setdefault("library_id", chunk["library_id"])

    def list_libraries(self, user_id: str) -> list[dict[str, Any]]:
        return deepcopy(self.load(user_id)["libraries"])

    def create_library(self, user_id: str, *, name: str, description: str = "") -> dict[str, Any]:
        store = self.load(user_id)
        now = utc_now_iso_z()
        library = {
            "id": make_id("creative-library"),
            "user_id": user_id,
            "name": name.strip(),
            "description": description.strip(),
            "enabled": True,
            "external": {},
            "createdAt": now,
            "updatedAt": now,
        }
        store["libraries"].append(library)
        self.save(user_id, store)
        return deepcopy(library)

    def library_exists(self, user_id: str, library_id: str) -> bool:
        return any(library.get("id") == library_id for library in self.load(user_id)["libraries"])

    def update_library(self, user_id: str, library_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        store = self.load(user_id)
        now = utc_now_iso_z()
        for library in store["libraries"]:
            if library.get("id") == library_id:
                library.update(updates)
                library["updatedAt"] = now
                self.save(user_id, store)
                return deepcopy(library)
        return None

    def delete_library(self, user_id: str, library_id: str) -> bool:
        if library_id == DEFAULT_LIBRARY_ID:
            return False
        store = self.load(user_id)
        before = len(store["libraries"])
        store["libraries"] = [library for library in store["libraries"] if library.get("id") != library_id]
        if len(store["libraries"]) == before:
            return False
        removed_idea_ids = {idea.get("id") for idea in store["ideas"] if idea.get("library_id") == library_id}
        store["ideas"] = [idea for idea in store["ideas"] if idea.get("library_id") != library_id]
        store["jobs"] = [job for job in store["jobs"] if job.get("library_id") != library_id]
        store["chunks"] = [chunk for chunk in store["chunks"] if chunk.get("library_id") != library_id and chunk.get("idea_id") not in removed_idea_ids]
        store["assets"] = [asset for asset in store["assets"] if asset.get("idea_id") not in removed_idea_ids]
        self.save(user_id, store)
        return True

    def create_job(
        self,
        user_id: str,
        source_url: str,
        *,
        library_id: str = DEFAULT_LIBRARY_ID,
        tags: list[str] | None = None,
        notes: str | None = None,
    ) -> dict[str, Any]:
        store = self.load(user_id)
        now = utc_now_iso_z()
        job = {
            "id": make_id("creative-job"),
            "user_id": user_id,
            "idea_id": None,
            "library_id": library_id,
            "source_url": source_url,
            "status": "queued",
            "stage": "queued",
            "error": None,
            "tags": tags or [],
            "notes": notes,
            "createdAt": now,
            "updatedAt": now,
            "completedAt": None,
        }
        store["jobs"].append(job)
        self.save(user_id, store)
        return deepcopy(job)

    def update_job(self, user_id: str, job_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        store = self.load(user_id)
        now = utc_now_iso_z()
        for job in store["jobs"]:
            if job.get("id") == job_id:
                job.update(updates)
                job["updatedAt"] = now
                if job.get("status") in {"completed", "failed"} and not job.get("completedAt"):
                    job["completedAt"] = now
                self.save(user_id, store)
                return deepcopy(job)
        return None

    def get_job(self, user_id: str, job_id: str) -> dict[str, Any] | None:
        store = self.load(user_id)
        for job in store["jobs"]:
            if job.get("id") == job_id:
                return deepcopy(job)
        return None

    def add_idea_bundle(
        self,
        user_id: str,
        *,
        idea: dict[str, Any],
        chunks: list[dict[str, Any]],
        assets: list[dict[str, Any]],
    ) -> dict[str, Any]:
        store = self.load(user_id)
        now = utc_now_iso_z()
        idea = {**idea, "createdAt": idea.get("createdAt") or now, "updatedAt": now}
        store["ideas"].append(idea)
        store["chunks"].extend(chunks)
        store["assets"].extend(assets)
        self.save(user_id, store)
        return deepcopy(idea)

    def list_ideas(
        self,
        user_id: str,
        *,
        library_id: str | None = None,
        query: str | None = None,
        tag: str | None = None,
        status: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        ideas = list(reversed(self.load(user_id)["ideas"]))
        if library_id:
            ideas = [idea for idea in ideas if idea.get("library_id") == library_id]
        if status:
            ideas = [idea for idea in ideas if idea.get("status") == status]
        if tag:
            ideas = [idea for idea in ideas if tag in (idea.get("tags") or [])]
        if query:
            q = query.casefold()
            ideas = [idea for idea in ideas if q in _idea_search_text(idea).casefold()]
        return deepcopy(ideas[offset : offset + limit])

    def get_idea(self, user_id: str, idea_id: str) -> dict[str, Any] | None:
        store = self.load(user_id)
        for idea in store["ideas"]:
            if idea.get("id") == idea_id:
                payload = deepcopy(idea)
                payload["chunks"] = [deepcopy(chunk) for chunk in store["chunks"] if chunk.get("idea_id") == idea_id]
                payload["assets"] = [deepcopy(asset) for asset in store["assets"] if asset.get("idea_id") == idea_id]
                return payload
        return None

    def update_idea(self, user_id: str, idea_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        store = self.load(user_id)
        now = utc_now_iso_z()
        for idea in store["ideas"]:
            if idea.get("id") == idea_id:
                idea.update(updates)
                idea["updatedAt"] = now
                self.save(user_id, store)
                return deepcopy(idea)
        return None

    def search(
        self,
        user_id: str,
        *,
        query: str,
        library_id: str | None = None,
        tags: list[str] | None = None,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        store = self.load(user_id)
        q = query.casefold()
        tag_set = set(tags or [])
        ideas_by_id = {
            idea.get("id"): idea
            for idea in store["ideas"]
            if not library_id or idea.get("library_id") == library_id
        }
        scored: list[tuple[int, dict[str, Any], list[dict[str, Any]]]] = []

        for idea_id, idea in ideas_by_id.items():
            if tag_set and not tag_set.issubset(set(idea.get("tags") or [])):
                continue
            chunks = [chunk for chunk in store["chunks"] if chunk.get("idea_id") == idea_id]
            haystacks = [_idea_search_text(idea), *[str(chunk.get("content") or "") for chunk in chunks]]
            score = sum(text.casefold().count(q) for text in haystacks) if q else 1
            if score > 0:
                scored.append((score, idea, chunks))

        scored.sort(key=lambda item: item[0], reverse=True)
        return [
            {
                "score": score,
                "idea": deepcopy(idea),
                "matched_chunks": deepcopy(chunks[:3]),
            }
            for score, idea, chunks in scored[:limit]
        ]

    def delete_idea(self, user_id: str, idea_id: str) -> bool:
        store = self.load(user_id)
        before = len(store["ideas"])
        store["ideas"] = [idea for idea in store["ideas"] if idea.get("id") != idea_id]
        if len(store["ideas"]) == before:
            return False
        store["chunks"] = [chunk for chunk in store["chunks"] if chunk.get("idea_id") != idea_id]
        store["assets"] = [asset for asset in store["assets"] if asset.get("idea_id") != idea_id]
        self.save(user_id, store)
        return True


def _idea_search_text(idea: dict[str, Any]) -> str:
    values: list[str] = []
    for key in (
        "source_url",
        "platform",
        "title",
        "summary",
        "hook",
        "pain_point",
        "visual_style",
        "audio_style",
        "target_audience",
        "replicable_template",
    ):
        value = idea.get(key)
        if value:
            values.append(str(value))
    for key in ("viral_points", "script_structure", "tags"):
        values.extend(str(value) for value in idea.get(key) or [])
    return "\n".join(values)


_store_instance: CreativeLibraryStore | None = None
_store_lock = threading.Lock()


def get_creative_library_store() -> CreativeLibraryStore:
    global _store_instance
    if _store_instance is not None:
        return _store_instance
    with _store_lock:
        if _store_instance is None:
            _store_instance = CreativeLibraryStore()
    return _store_instance
