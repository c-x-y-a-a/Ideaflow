from __future__ import annotations

import json
import re
import threading
import uuid
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from deerflow.config.paths import get_paths, make_safe_user_id


def utc_now_iso_z() -> str:
    return datetime.now(UTC).isoformat().removesuffix("+00:00") + "Z"


def make_id() -> str:
    return f"asset-{uuid.uuid4().hex}"


def create_empty_store() -> dict[str, Any]:
    now = utc_now_iso_z()
    return {
        "version": "1.0",
        "lastUpdated": now,
        "assets": [],
    }


class AssetLibraryStore:
    """Small JSON-backed asset library store for the product MVP."""

    def __init__(self, base_dir: Path | None = None) -> None:
        self._base_dir = base_dir
        self._lock = threading.RLock()

    def _user_dir(self, user_id: str) -> Path:
        safe_user_id = make_safe_user_id(user_id)
        if self._base_dir is not None:
            return self._base_dir / "users" / safe_user_id / "asset-library"
        return get_paths().user_dir(safe_user_id) / "asset-library"

    def files_dir(self, user_id: str) -> Path:
        return self._user_dir(user_id) / "files"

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
            if isinstance(data, dict):
                store.update(data)
            if not isinstance(store.get("assets"), list):
                store["assets"] = []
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

    def add_asset(self, user_id: str, asset: dict[str, Any]) -> dict[str, Any]:
        store = self.load(user_id)
        store["assets"].append(asset)
        self.save(user_id, store)
        return deepcopy(asset)

    def update_asset(self, user_id: str, asset_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        store = self.load(user_id)
        for index, asset in enumerate(store["assets"]):
            if asset.get("id") == asset_id:
                next_asset = {**asset, **updates, "updatedAt": utc_now_iso_z()}
                store["assets"][index] = next_asset
                self.save(user_id, store)
                return deepcopy(next_asset)
        return None

    def list_assets(
        self,
        user_id: str,
        *,
        query: str | None = None,
        asset_type: str | None = None,
        category: str | None = None,
        tag: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        assets = list(reversed(self.load(user_id)["assets"]))
        if asset_type and asset_type != "all":
            assets = [asset for asset in assets if asset.get("asset_type") == asset_type]
        if category:
            folded_category = category.casefold()
            assets = [asset for asset in assets if str(asset.get("category") or "").casefold() == folded_category]
        if tag:
            assets = [asset for asset in assets if tag in (asset.get("tags") or [])]
        if query:
            assets = [asset for asset in assets if _matches_asset_query(asset, query)]
        return deepcopy(assets[offset : offset + limit])

    def get_asset(self, user_id: str, asset_id: str) -> dict[str, Any] | None:
        for asset in self.load(user_id)["assets"]:
            if asset.get("id") == asset_id:
                return deepcopy(asset)
        return None

    def delete_asset(self, user_id: str, asset_id: str) -> dict[str, Any] | None:
        store = self.load(user_id)
        for asset in store["assets"]:
            if asset.get("id") == asset_id:
                store["assets"] = [item for item in store["assets"] if item.get("id") != asset_id]
                self.save(user_id, store)
                return deepcopy(asset)
        return None


def _asset_search_text(asset: dict[str, Any]) -> str:
    values = [
        str(asset.get("title") or ""),
        str(asset.get("filename") or ""),
        str(asset.get("category") or ""),
        str(asset.get("manual_description") or ""),
        str(asset.get("ai_description") or ""),
        str(asset.get("effective_description") or ""),
        str(asset.get("notes") or ""),
        str(asset.get("asset_type") or ""),
    ]
    values.extend(str(tag) for tag in asset.get("tags") or [])
    return "\n".join(values)


def _matches_asset_query(asset: dict[str, Any], query: str) -> bool:
    text = _asset_search_text(asset).casefold()
    folded_query = " ".join(query.casefold().split())
    if not folded_query:
        return True
    if folded_query in text:
        return True
    terms = _query_terms(folded_query)
    return any(term in text for term in terms)


def _query_terms(query: str) -> list[str]:
    terms: list[str] = []
    seen: set[str] = set()

    def add(term: str) -> None:
        cleaned = term.strip()
        if len(cleaned) >= 2 and cleaned not in seen:
            seen.add(cleaned)
            terms.append(cleaned)

    for token in re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]+", query):
        add(token)
        if re.fullmatch(r"[\u4e00-\u9fff]+", token) and len(token) > 2:
            for size in (2, 3, 4):
                for index in range(0, len(token) - size + 1):
                    add(token[index : index + size])

    return terms


_store_instance: AssetLibraryStore | None = None
_store_lock = threading.Lock()


def get_asset_library_store() -> AssetLibraryStore:
    global _store_instance
    if _store_instance is not None:
        return _store_instance
    with _store_lock:
        if _store_instance is None:
            _store_instance = AssetLibraryStore()
    return _store_instance
