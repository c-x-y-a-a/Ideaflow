from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from langchain.tools import tool
from langgraph.config import get_config

from app.gateway.creative_library.fastgpt import FastgptError, get_fastgpt_client
from deerflow.agents.human_input import read_human_input_response
from deerflow.config.paths import VIRTUAL_PATH_PREFIX, get_paths
from deerflow.runtime.user_context import resolve_runtime_user_id
from deerflow.tools.types import Runtime

_ALLOWED_EXTENSIONS = {".md", ".txt"}
_MAX_DOCUMENT_BYTES = 5 * 1024 * 1024
_CONFIRM_TEXTS = (
    "确认入库",
    "确认上传",
    "确认写入",
    "同意入库",
    "可以入库",
    "开始入库",
    "上传到知识库",
    "写入知识库",
    "yes",
    "confirm",
    "approved",
)
_CONTEXT_CONFIRM_TEXTS = ("确认", "同意", "可以", "开始", "yes", "confirm", "approved")
_CONFIRM_CONTEXT_TEXTS = ("入库", "知识库", "fastgpt", "上传", "写入")


@tool("upload_fastgpt_knowledge", parse_docstring=True)
def upload_fastgpt_knowledge_tool(
    runtime: Runtime,
    document_path: str,
    title: str | None = None,
    dataset_id: str | None = None,
    parent_id: str | None = None,
    index_prefix_title: bool = True,
    metadata_json: str | None = None,
) -> str:
    """Upload a Markdown or TXT document into FastGPT after user confirmation.

    Use this tool only after you have prepared a clean `.md` or `.txt` knowledge
    document, such as a video creative analysis, hook library, script case study,
    or reusable creation pattern. Do not pass raw video, image, PDF, DOCX, CSV,
    HTML, or arbitrary files to this tool; it rejects every extension except
    `.md` and `.txt`.

    This tool changes the external FastGPT knowledge base. Before calling this
    tool, summarize the exact upload settings and call `ask_clarification` with
    clarification_type="risk_confirmation" and options ["确认入库", "取消"].
    Include the document path, title, datasetId, whether `index_prefix_title`
    is enabled, and the important metadata. If the user asks to modify anything,
    update the settings and ask for confirmation again. Do not call this tool
    if the user cancels, has not confirmed, or is only discussing how to upload.

    Keep `title` concise and human-readable. Do NOT stuff many keywords, long
    outlines, or repeated headings into the title just to improve retrieval:
    title indexing can increase index volume and some advanced indexing
    capabilities require a paid FastGPT plan. Put details in the document body
    instead. For Markdown, use a small number of meaningful headings. For TXT,
    assume FastGPT cannot reliably infer heading hierarchy from formatting, so
    the collection title is the main title-like signal when `index_prefix_title`
    is enabled.

    Args:
        document_path: Path to a `.md` or `.txt` file under `/mnt/user-data/uploads`, `/mnt/user-data/workspace`, or `/mnt/user-data/outputs`.
        title: Optional concise collection title. If empty, the file stem is used.
        dataset_id: Optional FastGPT datasetId. Leave empty to use the default datasetId from Settings > Config > FastGPT.
        parent_id: Optional FastGPT parent folder/collection id. Leave empty for the dataset root.
        index_prefix_title: Whether to ask FastGPT to prefix/use the collection title in indexing. Use true by default, but keep the title short.
        metadata_json: Optional JSON object string for metadata, such as {"source_url":"...","category":"pet"}.
    """
    try:
        if not _has_recent_upload_confirmation(runtime):
            return (
                "Error: FastGPT upload requires explicit user confirmation first. "
                "Summarize the document path, title, datasetId, index_prefix_title setting, and metadata, "
                "then ask the user to choose 确认入库 or 取消 before calling upload_fastgpt_knowledge."
            )

        user_id = resolve_runtime_user_id(runtime)
        actual_path = _resolve_thread_document_path(runtime, document_path, user_id=user_id)
        if actual_path.suffix.lower() not in _ALLOWED_EXTENSIONS:
            return "Error: FastGPT upload only accepts .md or .txt documents."
        if not actual_path.is_file():
            return f"Error: Document not found: {document_path}"
        if actual_path.stat().st_size > _MAX_DOCUMENT_BYTES:
            return "Error: Document is too large for this MVP uploader. Keep the .md/.txt file under 5 MB."

        content = actual_path.read_text(encoding="utf-8-sig", errors="replace").strip()
        if not content:
            return "Error: Document content is empty."

        client = get_fastgpt_client(user_id)
        if client is None:
            return "Error: FastGPT is not enabled or missing base URL/API key in Settings > Config."

        metadata = _parse_metadata(metadata_json)
        metadata.setdefault("source_document_path", document_path)
        collection_id = client.upload_text_collection(
            dataset_id=(dataset_id or "").strip() or _default_dataset_id(user_id),
            name=_safe_title(title, actual_path),
            content=content,
            parent_id=(parent_id or "").strip() or None,
            index_prefix_title=bool(index_prefix_title),
            metadata=metadata,
        )
        return json.dumps(
            {
                "status": "uploaded",
                "collection_id": collection_id,
                "document_path": document_path,
                "title": _safe_title(title, actual_path),
                "index_prefix_title": bool(index_prefix_title),
            },
            ensure_ascii=False,
        )
    except FastgptError as exc:
        return f"Error: FastGPT upload failed: {exc}"
    except Exception as exc:
        return f"Error: {type(exc).__name__}: {exc}"


def _message_text(message: object) -> str:
    content = getattr(message, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        text_parts: list[str] = []
        for part in content:
            if isinstance(part, str):
                text_parts.append(part)
            elif isinstance(part, dict) and isinstance(part.get("text"), str):
                text_parts.append(part["text"])
        return "\n".join(text_parts)
    return str(content or "")


def _has_recent_upload_confirmation(runtime: Runtime) -> bool:
    messages = (runtime.state or {}).get("messages") or []
    recent_messages = list(messages)[-16:]
    for index, message in enumerate(recent_messages):
        additional_kwargs = getattr(message, "additional_kwargs", None)
        response = read_human_input_response(additional_kwargs)
        if response:
            value = response.get("value", "").strip().lower()
            if _is_explicit_upload_confirmation(value):
                return True

        if getattr(message, "type", None) != "human":
            continue
        text = _message_text(message).strip().lower()
        if _is_explicit_upload_confirmation(text):
            return True
        if any(confirm.lower() in text for confirm in _CONTEXT_CONFIRM_TEXTS):
            previous_context = "\n".join(_message_text(item).lower() for item in recent_messages[max(0, index - 4) : index])
            if any(marker.lower() in previous_context for marker in _CONFIRM_CONTEXT_TEXTS):
                return True
    return False


def _is_explicit_upload_confirmation(value: str) -> bool:
    return any(text.lower() in value for text in _CONFIRM_TEXTS)


def _default_dataset_id(user_id: str) -> str:
    from app.gateway.integrations_config import get_integrations_config_store

    section = get_integrations_config_store().load(user_id).get("fastgpt", {})
    if isinstance(section, dict):
        dataset_id = str(section.get("default_dataset_id") or "").strip()
        if dataset_id:
            return dataset_id
    raise FastgptError("FastGPT default datasetId is not configured.")


def _get_thread_id(runtime: Runtime) -> str | None:
    thread_id = runtime.context.get("thread_id") if runtime.context else None
    if thread_id:
        return thread_id

    runtime_config = getattr(runtime, "config", None) or {}
    thread_id = runtime_config.get("configurable", {}).get("thread_id")
    if thread_id:
        return thread_id

    try:
        return get_config().get("configurable", {}).get("thread_id")
    except RuntimeError:
        return None


def _resolve_thread_document_path(runtime: Runtime, document_path: str, *, user_id: str) -> Path:
    thread_id = _get_thread_id(runtime)
    if not thread_id:
        raise ValueError("Thread ID is not available.")

    thread_data = (runtime.state or {}).get("thread_data") or {}
    allowed_dirs = [
        Path(path).resolve()
        for path in (
            thread_data.get("uploads_path"),
            thread_data.get("workspace_path"),
            thread_data.get("outputs_path"),
        )
        if path
    ]
    if not allowed_dirs:
        raise ValueError("Thread file directories are not available.")

    stripped = document_path.lstrip("/")
    virtual_prefix = VIRTUAL_PATH_PREFIX.lstrip("/")
    if stripped == virtual_prefix or stripped.startswith(virtual_prefix + "/"):
        actual_path = get_paths().resolve_virtual_path(thread_id, document_path, user_id=user_id)
    else:
        actual_path = Path(document_path).expanduser().resolve()

    resolved = actual_path.resolve()
    for allowed_dir in allowed_dirs:
        try:
            resolved.relative_to(allowed_dir)
            return resolved
        except ValueError:
            continue
    raise ValueError("Document must be under /mnt/user-data/uploads, /mnt/user-data/workspace, or /mnt/user-data/outputs.")


def _safe_title(title: str | None, path: Path) -> str:
    cleaned = " ".join((title or path.stem).split()).strip()
    return cleaned[:80] or path.stem[:80] or "FastGPT Knowledge"


def _parse_metadata(metadata_json: str | None) -> dict[str, Any]:
    if not metadata_json or not metadata_json.strip():
        return {}
    value = json.loads(metadata_json)
    if not isinstance(value, dict):
        raise ValueError("metadata_json must be a JSON object string.")
    return value
