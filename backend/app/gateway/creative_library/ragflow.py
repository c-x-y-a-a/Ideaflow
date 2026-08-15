from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Any

import httpx

from app.gateway.integrations_config import get_integrations_config_store


class RagflowError(RuntimeError):
    """Raised when the optional RAGFlow backend rejects a request."""


@dataclass(frozen=True)
class RagflowConfig:
    base_url: str
    api_key: str
    embedding_model: str | None = None
    chunk_method: str = "naive"
    chunk_token_num: int = 512

    @classmethod
    def from_env(cls) -> "RagflowConfig | None":
        base_url = os.environ.get("RAGFLOW_BASE_URL", "").strip().rstrip("/")
        api_key = os.environ.get("RAGFLOW_API_KEY", "").strip()
        if not base_url or not api_key:
            return None
        chunk_token_raw = os.environ.get("RAGFLOW_CHUNK_TOKEN_NUM", "512")
        try:
            chunk_token_num = int(chunk_token_raw)
        except ValueError:
            chunk_token_num = 512
        return cls(
            base_url=base_url,
            api_key=api_key,
            embedding_model=os.environ.get("RAGFLOW_EMBEDDING_MODEL", "").strip() or None,
            chunk_method=os.environ.get("RAGFLOW_CHUNK_METHOD", "naive").strip() or "naive",
            chunk_token_num=chunk_token_num,
        )

    @classmethod
    def from_user_config(cls, user_id: str) -> "RagflowConfig | None":
        config = get_integrations_config_store().load(user_id).get("ragflow", {})
        if not isinstance(config, dict):
            return cls.from_env()
        enabled = bool(config.get("enabled"))
        base_url = str(config.get("base_url") or "").strip().rstrip("/")
        api_key = str(config.get("api_key") or "").strip()
        if enabled and base_url and api_key:
            try:
                chunk_token_num = int(config.get("chunk_token_num") or 512)
            except (TypeError, ValueError):
                chunk_token_num = 512
            return cls(
                base_url=base_url,
                api_key=api_key,
                embedding_model=str(config.get("embedding_model") or "").strip() or None,
                chunk_method=str(config.get("chunk_method") or "naive").strip() or "naive",
                chunk_token_num=chunk_token_num,
            )
        return cls.from_env()


class RagflowClient:
    def __init__(self, config: RagflowConfig) -> None:
        self._config = config

    def create_dataset(self, *, name: str, description: str = "") -> str:
        payload: dict[str, Any] = {
            "name": _safe_dataset_name(name),
            "description": description,
            "chunk_method": self._config.chunk_method,
            "parser_config": {"chunk_token_num": self._config.chunk_token_num},
        }
        if self._config.embedding_model:
            payload["embedding_model"] = self._config.embedding_model
        data = self._request("POST", "/api/v1/datasets", json=payload)
        dataset = data.get("data")
        if isinstance(dataset, dict) and isinstance(dataset.get("id"), str):
            return dataset["id"]
        raise RagflowError("RAGFlow did not return a dataset id.")

    def upload_text_document(
        self,
        *,
        dataset_id: str,
        filename: str,
        content: str,
    ) -> list[str]:
        files = {
            "file": (
                _safe_filename(filename),
                content.encode("utf-8"),
                "text/markdown; charset=utf-8",
            )
        }
        data = self._request(
            "POST",
            f"/api/v1/datasets/{dataset_id}/documents",
            files=files,
        )
        documents = data.get("data")
        if isinstance(documents, list):
            return [doc["id"] for doc in documents if isinstance(doc, dict) and isinstance(doc.get("id"), str)]
        if isinstance(documents, dict) and isinstance(documents.get("id"), str):
            return [documents["id"]]
        return []

    def parse_documents(self, *, dataset_id: str, document_ids: list[str]) -> None:
        if not document_ids:
            return
        self._request(
            "POST",
            f"/api/v1/datasets/{dataset_id}/chunks",
            json={"document_ids": document_ids},
        )

    def _request(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        headers = kwargs.pop("headers", {})
        headers["Authorization"] = f"Bearer {self._config.api_key}"
        url = f"{self._config.base_url}{path}"
        try:
            with httpx.Client(timeout=httpx.Timeout(60.0, connect=10.0)) as client:
                response = client.request(method, url, headers=headers, **kwargs)
        except httpx.HTTPError as exc:
            raise RagflowError(f"RAGFlow request failed: {exc}") from exc
        if response.status_code >= 400:
            raise RagflowError(f"RAGFlow returned HTTP {response.status_code}: {response.text[:300]}")
        try:
            payload = response.json()
        except ValueError as exc:
            raise RagflowError("RAGFlow returned a non-JSON response.") from exc
        code = payload.get("code")
        if code not in (None, 0):
            raise RagflowError(str(payload.get("message") or payload.get("msg") or payload)[:500])
        return payload if isinstance(payload, dict) else {}


def get_ragflow_client(user_id: str | None = None) -> RagflowClient | None:
    config = RagflowConfig.from_user_config(user_id) if user_id else RagflowConfig.from_env()
    return RagflowClient(config) if config else None


def ragflow_dataset_name(*, user_id: str, library_id: str, name: str) -> str:
    suffix = library_id.removeprefix("creative-library-")[:12]
    safe_user = re.sub(r"[^A-Za-z0-9_-]+", "-", user_id).strip("-")[:24] or "user"
    base = f"deerflow-{safe_user}-{suffix}-{name}".strip("-")
    return _safe_dataset_name(base)


def render_idea_markdown(idea: dict[str, Any], chunks: list[dict[str, Any]]) -> str:
    lines = [
        f"# {idea.get('title') or 'Untitled Creative Idea'}",
        "",
        f"- Source URL: {idea.get('source_url') or ''}",
        f"- Platform: {idea.get('platform') or ''}",
        f"- Tags: {', '.join(idea.get('tags') or [])}",
        "",
        "## Summary",
        str(idea.get("summary") or ""),
        "",
        "## Hook",
        str(idea.get("hook") or ""),
        "",
        "## Pain Point",
        str(idea.get("pain_point") or ""),
        "",
        "## Viral Points",
        *[f"- {item}" for item in (idea.get("viral_points") or [])],
        "",
        "## Script Structure",
        *[f"- {item}" for item in (idea.get("script_structure") or [])],
        "",
        "## Visual Style",
        str(idea.get("visual_style") or ""),
        "",
        "## Audio Style",
        str(idea.get("audio_style") or ""),
        "",
        "## Target Audience",
        str(idea.get("target_audience") or ""),
        "",
        "## Reusable Template",
        str(idea.get("replicable_template") or ""),
    ]
    chunk_text = [str(chunk.get("content") or "") for chunk in chunks if chunk.get("content")]
    if chunk_text:
        lines.extend(["", "## Local RAG Chunks", *[f"- {text}" for text in chunk_text]])
    return "\n".join(lines).strip() + "\n"


def _safe_dataset_name(name: str) -> str:
    cleaned = re.sub(r"\s+", " ", name).strip()
    return cleaned[:128] or "DeerFlow Creative Library"


def _safe_filename(filename: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", filename).strip("-._")
    return (stem[:120] or "creative-idea") + ".md"
