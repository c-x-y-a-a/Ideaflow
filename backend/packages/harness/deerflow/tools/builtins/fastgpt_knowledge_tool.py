from __future__ import annotations

import json
from typing import Any

from langchain.tools import tool

from app.gateway.creative_library.fastgpt import FastgptError, get_fastgpt_client
from app.gateway.creative_library.knowledge_bases import (
    allowed_fastgpt_dataset_ids,
    list_configured_fastgpt_knowledge_bases,
)
from deerflow.runtime.user_context import resolve_runtime_user_id
from deerflow.tools.types import Runtime

_MAX_RESULTS = 12
_MAX_SNIPPET_CHARS = 900


@tool("list_configured_knowledge_bases", parse_docstring=True)
def list_configured_knowledge_bases_tool(runtime: Runtime) -> str:
    """List the user's configured FastGPT knowledge-base connections.

    Use this tool when you need to know which knowledge bases are available,
    what each base is about, or which dataset_id should be passed to
    search_fastgpt_knowledge. The listed dataset_id values are the only
    user-configured FastGPT knowledge bases; do not invent other dataset IDs.
    """
    user_id = resolve_runtime_user_id(runtime)
    bases = list_configured_fastgpt_knowledge_bases(user_id, enabled_only=True)
    if not bases:
        return json.dumps(
            {
                "type": "configured_knowledge_bases",
                "knowledge_bases": [],
                "message": "No enabled FastGPT knowledge-base connections are configured.",
            },
            ensure_ascii=False,
        )
    return json.dumps(
        {
            "type": "configured_knowledge_bases",
            "knowledge_bases": bases,
            "usage": "Choose the most relevant dataset_id and pass it to search_fastgpt_knowledge. Search multiple bases with multiple tool calls when needed.",
        },
        ensure_ascii=False,
    )


@tool("search_fastgpt_knowledge", parse_docstring=True)
def search_fastgpt_knowledge_tool(
    runtime: Runtime,
    query: str,
    dataset_id: str | None = None,
    limit: int | None = None,
    similarity: float | None = None,
    search_mode: str | None = None,
    using_rerank: bool | None = None,
) -> str:
    """Search the connected FastGPT knowledge base and return relevant snippets.

    Use this tool before answering questions that require the user's external
    knowledge base, creative library, video idea library, hooks, scripts,
    viral-case references, factual material, or stored examples. Prefer this
    tool over guessing when the user asks for content that may be in FastGPT.
    The tool only retrieves knowledge; synthesize the final answer yourself.

    Args:
        query: The natural-language search query or creative/factual question.
        dataset_id: Optional FastGPT datasetId. Leave empty to use the default datasetId from Settings > Config > FastGPT.
        limit: Optional FastGPT search limit. Leave empty to use Settings.
        similarity: Optional similarity threshold from 0 to 1. Leave empty to use Settings.
        search_mode: Optional FastGPT search mode, such as "embedding", "fullTextRecall", or "mixedRecall". Leave empty to use Settings.
        using_rerank: Optional rerank toggle. Leave empty to use Settings.
    """
    try:
        cleaned_query = query.strip()
        if not cleaned_query:
            return "Error: FastGPT knowledge search query is empty."

        user_id = resolve_runtime_user_id(runtime)
        cleaned_dataset_id = (dataset_id or "").strip()
        validation_error = _validate_dataset_id(user_id, cleaned_dataset_id)
        if validation_error:
            return validation_error

        client = get_fastgpt_client(user_id)
        if client is None:
            return "Error: FastGPT is not enabled or missing base URL/API key in Settings > Config."

        payload = client.search_dataset(
            text=cleaned_query,
            dataset_id=cleaned_dataset_id or None,
            limit=_coerce_limit(limit),
            similarity=_coerce_similarity(similarity),
            search_mode=search_mode,
            using_rerank=using_rerank,
        )
        items = _extract_search_items(payload)
        if not items:
            return "FastGPT knowledge search returned no matching snippets."

        sources: list[dict[str, Any]] = []
        lines = ["FastGPT knowledge search results:"]
        for index, item in enumerate(items[:_MAX_RESULTS], start=1):
            snippet = _extract_snippet(item)
            source = _extract_source(item)
            score = _extract_score(item)
            source_id = _extract_source_id(item) or f"fastgpt-{index}"
            header_parts = [f"[{index}]"]
            if source:
                header_parts.append(f"source: {source}")
            if score:
                header_parts.append(f"score: {score}")
            lines.append(" ".join(header_parts))
            lines.append(snippet or json.dumps(item, ensure_ascii=False)[:_MAX_SNIPPET_CHARS])
            sources.append(
                {
                    "index": index,
                    "id": source_id,
                    "title": source or f"Knowledge snippet {index}",
                    "snippet": snippet or json.dumps(item, ensure_ascii=False)[:_MAX_SNIPPET_CHARS],
                    "score": score,
                    "dataset_id": cleaned_dataset_id or "",
                    "url": _extract_url(item),
                }
            )
        text = "\n\n".join(lines)
        return json.dumps(
            {
                "type": "fastgpt_knowledge_search",
                "query": cleaned_query,
                "text": text,
                "knowledge_sources": sources,
                "answer_instructions": (
                    "Use the retrieved snippets to answer the user. When a claim relies on a snippet, "
                    "mention the source title or snippet index in natural language."
                ),
            },
            ensure_ascii=False,
        )
    except FastgptError as exc:
        return f"Error: FastGPT knowledge search failed: {exc}"
    except Exception as exc:
        return f"Error: {type(exc).__name__}: {exc}"


def _validate_dataset_id(user_id: str, dataset_id: str) -> str:
    if not dataset_id:
        return ""
    allowed_ids = allowed_fastgpt_dataset_ids(user_id)
    if not allowed_ids:
        return ""
    if dataset_id in allowed_ids:
        return ""
    bases = list_configured_fastgpt_knowledge_bases(user_id, enabled_only=True)
    return json.dumps(
        {
            "type": "fastgpt_knowledge_search_error",
            "error": "dataset_id is not one of the user's enabled configured knowledge bases.",
            "requested_dataset_id": dataset_id,
            "available_knowledge_bases": bases,
            "next_step": "Choose one of the available dataset_id values, or call list_configured_knowledge_bases before searching.",
        },
        ensure_ascii=False,
    )


def _coerce_limit(value: int | None) -> int | None:
    if value is None:
        return None
    return max(1, min(int(value), 50000))


def _coerce_similarity(value: float | None) -> float | None:
    if value is None:
        return None
    return max(0.0, min(float(value), 1.0))


def _extract_search_items(payload: dict[str, Any]) -> list[dict[str, Any]]:
    data = payload.get("data")
    candidates = _list_like_values(data)
    if not candidates:
        candidates = _list_like_values(payload)
    return [item for item in candidates if isinstance(item, dict)]


def _list_like_values(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        for key in ("list", "results", "result", "data", "chunks", "items"):
            nested = value.get(key)
            if isinstance(nested, list):
                return nested
            if isinstance(nested, dict):
                nested_items = _list_like_values(nested)
                if nested_items:
                    return nested_items
    return []


def _extract_snippet(item: dict[str, Any]) -> str:
    question = _string_value(item, ("q", "question"))
    answer = _string_value(item, ("a", "answer"))
    if question or answer:
        combined = "\n".join(part for part in (f"Q: {question}" if question else "", f"A: {answer}" if answer else "") if part)
        return _clip(combined)

    direct = _string_value(item, ("content", "text", "chunk", "quote", "pageContent", "rawText"))
    if direct:
        return _clip(direct)

    metadata = item.get("metadata")
    if isinstance(metadata, dict):
        nested = _string_value(metadata, ("content", "text", "chunk", "quote", "description"))
        if nested:
            return _clip(nested)
    return ""


def _extract_source(item: dict[str, Any]) -> str:
    source = _string_value(
        item,
        (
            "sourceName",
            "source",
            "collectionName",
            "datasetName",
            "fileName",
            "filename",
            "name",
            "title",
        ),
    )
    if source:
        return _clip(source, max_chars=160)

    metadata = item.get("metadata")
    if isinstance(metadata, dict):
        nested = _string_value(metadata, ("source", "title", "fileName", "filename", "name", "url"))
        if nested:
            return _clip(nested, max_chars=160)
    return ""


def _extract_source_id(item: dict[str, Any]) -> str:
    source_id = _string_value(
        item,
        (
            "id",
            "_id",
            "chunkId",
            "chunk_id",
            "collectionId",
            "collection_id",
            "sourceId",
            "source_id",
        ),
    )
    if source_id:
        return _clip(source_id, max_chars=120)

    metadata = item.get("metadata")
    if isinstance(metadata, dict):
        nested = _string_value(metadata, ("id", "_id", "chunkId", "collectionId", "sourceId"))
        if nested:
            return _clip(nested, max_chars=120)
    return ""


def _extract_url(item: dict[str, Any]) -> str:
    url = _string_value(item, ("url", "sourceUrl", "source_url"))
    if url:
        return _clip(url, max_chars=500)

    metadata = item.get("metadata")
    if isinstance(metadata, dict):
        nested = _string_value(metadata, ("url", "sourceUrl", "source_url"))
        if nested:
            return _clip(nested, max_chars=500)
    return ""


def _extract_score(item: dict[str, Any]) -> str:
    for key in ("score", "similarity", "rerankScore", "rrfScore"):
        value = item.get(key)
        if isinstance(value, (int, float)):
            return f"{value:.4g}"
        if isinstance(value, str) and value.strip():
            return value.strip()[:32]
    return ""


def _string_value(mapping: dict[str, Any], keys: tuple[str, ...]) -> str:
    for key in keys:
        value = mapping.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _clip(value: str, *, max_chars: int = _MAX_SNIPPET_CHARS) -> str:
    cleaned = " ".join(value.split())
    if len(cleaned) <= max_chars:
        return cleaned
    return f"{cleaned[: max_chars - 1]}..."
