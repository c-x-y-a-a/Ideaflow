from __future__ import annotations

import mimetypes
import os
import uuid
from dataclasses import dataclass
from pathlib import Path

from deerflow.config.paths import make_safe_user_id


class OssStorageConfigError(RuntimeError):
    pass


@dataclass(frozen=True)
class OssUploadResult:
    object_key: str
    signed_url: str
    expires_seconds: int


def load_oss_config(user_id: str) -> dict[str, object]:
    config: dict[str, object] = {}
    try:
        from app.gateway.integrations_config import get_integrations_config_store

        stored = get_integrations_config_store().load(user_id)
        section = stored.get("oss")
        if isinstance(section, dict):
            config.update(section)
    except Exception:
        config = {}

    return {
        "enabled": bool(config.get("enabled")) or os.getenv("ALIYUN_OSS_ENABLED", "").lower() in {"1", "true", "yes", "on"},
        "endpoint": (str(config.get("endpoint") or os.getenv("ALIYUN_OSS_ENDPOINT") or "")).strip(),
        "bucket": (str(config.get("bucket") or os.getenv("ALIYUN_OSS_BUCKET") or "")).strip(),
        "access_key_id": (str(config.get("access_key_id") or os.getenv("ALIYUN_OSS_ACCESS_KEY_ID") or "")).strip(),
        "access_key_secret": (str(config.get("access_key_secret") or os.getenv("ALIYUN_OSS_ACCESS_KEY_SECRET") or "")).strip(),
        "object_prefix": (str(config.get("object_prefix") or os.getenv("ALIYUN_OSS_OBJECT_PREFIX") or "deerflow/media-inputs")).strip(),
        "signed_url_expires_seconds": _positive_int(
            config.get("signed_url_expires_seconds") or os.getenv("ALIYUN_OSS_SIGNED_URL_EXPIRES_SECONDS"),
            default=21600,
            minimum=300,
            maximum=604800,
        ),
    }


def oss_enabled_for_user(user_id: str) -> bool:
    return bool(load_oss_config(user_id).get("enabled"))


def upload_file_and_sign(
    *,
    user_id: str,
    local_path: Path,
    content_type: str | None = None,
    thread_id: str | None = None,
    purpose: str = "media-inputs",
) -> OssUploadResult:
    config = load_oss_config(user_id)
    if not config["enabled"]:
        raise OssStorageConfigError("Aliyun OSS is not enabled in Settings > Config.")

    endpoint = str(config["endpoint"])
    bucket_name = str(config["bucket"])
    access_key_id = str(config["access_key_id"])
    access_key_secret = str(config["access_key_secret"])
    if not endpoint or not bucket_name or not access_key_id or not access_key_secret:
        raise OssStorageConfigError(
            "Aliyun OSS endpoint, bucket, access key id, and access key secret must be configured."
        )

    if not local_path.is_file():
        raise OssStorageConfigError(f"OSS upload source file not found: {local_path}")

    object_key = _build_object_key(
        prefix=str(config["object_prefix"]),
        user_id=user_id,
        thread_id=thread_id,
        purpose=purpose,
        filename=local_path.name,
    )
    resolved_content_type = content_type or mimetypes.guess_type(local_path.name)[0] or "application/octet-stream"

    try:
        import oss2  # type: ignore[import-not-found]
    except ImportError as exc:
        raise OssStorageConfigError(
            "Aliyun OSS upload requires the optional Python package 'oss2'. Install it in the backend environment first."
        ) from exc

    auth = oss2.Auth(access_key_id, access_key_secret)
    bucket = oss2.Bucket(auth, endpoint, bucket_name)
    bucket.put_object_from_file(
        object_key,
        str(local_path),
        headers={"Content-Type": resolved_content_type},
    )
    expires_seconds = int(config["signed_url_expires_seconds"])
    signed_url = bucket.sign_url("GET", object_key, expires_seconds)
    return OssUploadResult(
        object_key=object_key,
        signed_url=signed_url,
        expires_seconds=expires_seconds,
    )


def _build_object_key(
    *,
    prefix: str,
    user_id: str,
    thread_id: str | None,
    purpose: str,
    filename: str,
) -> str:
    clean_prefix = _clean_key_part(prefix.strip("/")) or "deerflow/media-inputs"
    safe_user_id = make_safe_user_id(user_id)
    safe_thread_id = _clean_key_part(thread_id or "no-thread")
    safe_purpose = _clean_key_part(purpose) or "media-inputs"
    suffix = Path(filename).suffix.lower()
    safe_suffix = suffix if suffix and len(suffix) <= 12 else ""
    return f"{clean_prefix}/{safe_user_id}/{safe_thread_id}/{safe_purpose}/{uuid.uuid4().hex}{safe_suffix}"


def _clean_key_part(value: str) -> str:
    cleaned = []
    for char in value:
        if char.isalnum() or char in {"-", "_", "/"}:
            cleaned.append(char)
        else:
            cleaned.append("-")
    return "/".join(part for part in "".join(cleaned).split("/") if part)


def _positive_int(value: object, *, default: int, minimum: int, maximum: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        parsed = default
    return min(max(parsed, minimum), maximum)
