from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Any

import httpx

from app.gateway.integrations_config import get_integrations_config_store


class FastgptError(RuntimeError):
    """Raised when the optional FastGPT backend rejects a request."""


@dataclass(frozen=True)
class FastgptConfig:
    base_url: str
    api_key: str
    default_dataset_id: str | None = None
    search_limit: int = 5000
    similarity: float = 0.2
    search_mode: str = "embedding"
    using_rerank: bool = False
    vector_model: str | None = None
    agent_model: str | None = None
    vlm_model: str | None = None
    training_type: str = "chunk"
    chunk_setting_mode: str = "auto"

    @classmethod
    def from_env(cls) -> "FastgptConfig | None":
        base_url = os.environ.get("FASTGPT_BASE_URL", "").strip().rstrip("/")
        api_key = os.environ.get("FASTGPT_API_KEY", "").strip()
        if not base_url or not api_key:
            return None
        return cls(
            base_url=base_url,
            api_key=api_key,
            default_dataset_id=os.environ.get("FASTGPT_DEFAULT_DATASET_ID", "").strip() or None,
            search_limit=_parse_int(os.environ.get("FASTGPT_SEARCH_LIMIT"), 5000),
            similarity=_parse_float(os.environ.get("FASTGPT_SIMILARITY"), 0.2),
            search_mode=os.environ.get("FASTGPT_SEARCH_MODE", "embedding").strip() or "embedding",
            using_rerank=_parse_bool(os.environ.get("FASTGPT_USING_RERANK")),
            vector_model=os.environ.get("FASTGPT_VECTOR_MODEL", "").strip() or None,
            agent_model=os.environ.get("FASTGPT_AGENT_MODEL", "").strip() or None,
            vlm_model=os.environ.get("FASTGPT_VLM_MODEL", "").strip() or None,
            training_type=os.environ.get("FASTGPT_TRAINING_TYPE", "chunk").strip() or "chunk",
            chunk_setting_mode=os.environ.get("FASTGPT_CHUNK_SETTING_MODE", "auto").strip() or "auto",
        )

    @classmethod
    def from_user_config(cls, user_id: str) -> "FastgptConfig | None":
        config = get_integrations_config_store().load(user_id).get("fastgpt", {})
        if not isinstance(config, dict):
            return cls.from_env()
        enabled = bool(config.get("enabled"))
        base_url = str(config.get("base_url") or "").strip().rstrip("/")
        api_key = str(config.get("api_key") or "").strip()
        if enabled and base_url and api_key:
            return cls(
                base_url=base_url,
                api_key=api_key,
                default_dataset_id=str(config.get("default_dataset_id") or "").strip() or None,
                search_limit=_parse_int(config.get("search_limit"), 5000),
                similarity=_parse_float(config.get("similarity"), 0.2),
                search_mode=str(config.get("search_mode") or "embedding").strip() or "embedding",
                using_rerank=bool(config.get("using_rerank")),
                vector_model=str(config.get("vector_model") or "").strip() or None,
                agent_model=str(config.get("agent_model") or "").strip() or None,
                vlm_model=str(config.get("vlm_model") or "").strip() or None,
                training_type=str(config.get("training_type") or "chunk").strip() or "chunk",
                chunk_setting_mode=str(config.get("chunk_setting_mode") or "auto").strip() or "auto",
            )
        return cls.from_env()


class FastgptClient:
    def __init__(self, config: FastgptConfig) -> None:
        self._config = config

    def upload_text_collection(
        self,
        *,
        dataset_id: str,
        name: str,
        content: str,
        parent_id: str | None = None,
        index_prefix_title: bool = True,
        metadata: dict[str, Any] | None = None,
    ) -> str | None:
        payload = {
            "text": content,
            "datasetId": dataset_id,
            "parentId": parent_id,
            "name": _safe_name(name),
            "trainingType": self._config.training_type,
            "chunkSettingMode": self._config.chunk_setting_mode,
            "indexPrefixTitle": index_prefix_title,
            "qaPrompt": "",
            "metadata": metadata or {},
        }
        data = self._request("POST", "/core/dataset/collection/create/text", json=payload)
        return _extract_id(data.get("data"), keys=("collectionId", "_id", "id"))

    def search_dataset(
        self,
        *,
        text: str,
        dataset_id: str | None = None,
        limit: int | None = None,
        similarity: float | None = None,
        search_mode: str | None = None,
        using_rerank: bool | None = None,
    ) -> dict[str, Any]:
        resolved_dataset_id = (dataset_id or self._config.default_dataset_id or "").strip()
        if not resolved_dataset_id:
            raise FastgptError("FastGPT default datasetId is not configured.")
        payload = {
            "datasetId": resolved_dataset_id,
            "text": text.strip(),
            "limit": limit if limit is not None else self._config.search_limit,
            "similarity": similarity if similarity is not None else self._config.similarity,
            "searchMode": (search_mode or self._config.search_mode or "embedding").strip(),
            "usingReRank": self._config.using_rerank if using_rerank is None else using_rerank,
        }
        return self._request("POST", "/core/dataset/searchTest", json=payload)

    def _request(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        headers = kwargs.pop("headers", {})
        headers["Authorization"] = f"Bearer {self._config.api_key}"
        if "json" in kwargs:
            headers["Content-Type"] = "application/json"
        url = f"{self._config.base_url}{path}"
        try:
            with httpx.Client(timeout=httpx.Timeout(60.0, connect=10.0)) as client:
                response = client.request(method, url, headers=headers, **kwargs)
        except httpx.HTTPError as exc:
            raise FastgptError(f"FastGPT request failed: {exc}") from exc
        if response.status_code >= 400:
            raise FastgptError(f"FastGPT returned HTTP {response.status_code}: {response.text[:300]}")
        try:
            payload = response.json()
        except ValueError as exc:
            raise FastgptError("FastGPT returned a non-JSON response.") from exc
        if not isinstance(payload, dict):
            raise FastgptError("FastGPT returned an unexpected response.")
        code = payload.get("code")
        if code not in (None, 0, 200):
            raise FastgptError(str(payload.get("message") or payload.get("statusText") or payload)[:500])
        return payload


def get_fastgpt_client(user_id: str | None = None) -> FastgptClient | None:
    config = FastgptConfig.from_user_config(user_id) if user_id else FastgptConfig.from_env()
    return FastgptClient(config) if config else None


def _extract_id(value: Any, *, keys: tuple[str, ...]) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    if isinstance(value, dict):
        for key in keys:
            candidate = value.get(key)
            if isinstance(candidate, str) and candidate.strip():
                return candidate.strip()
    return None


def _safe_name(name: str) -> str:
    cleaned = re.sub(r"\s+", " ", name).strip()
    return cleaned[:80] or "DeerFlow Creative Library"


def _parse_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _parse_float(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _parse_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}
