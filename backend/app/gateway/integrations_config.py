from __future__ import annotations

import json
import threading
import uuid
from copy import deepcopy
from pathlib import Path
from typing import Any

from deerflow.config.paths import get_paths, make_safe_user_id


def create_empty_integrations_config() -> dict[str, Any]:
    return {
        "version": "1.0",
        "ragflow": {
            "enabled": False,
            "base_url": "",
            "api_key": "",
            "embedding_model": "",
            "chunk_method": "naive",
            "chunk_token_num": 512,
        },
        "fastgpt": {
            "enabled": False,
            "base_url": "",
            "api_key": "",
            "default_dataset_id": "",
            "search_limit": 5000,
            "similarity": 0.2,
            "search_mode": "embedding",
            "using_rerank": False,
            "vector_model": "",
            "agent_model": "",
            "vlm_model": "",
            "training_type": "chunk",
            "chunk_setting_mode": "auto",
        },
        "image_generation": {
            "enabled": False,
            "base_url": "",
            "api_key": "",
            "model": "",
            "default_size": "1024x1024",
            "quality": "",
        },
        "video_generation": {
            "enabled": False,
            "base_url": "",
            "api_key": "",
            "model": "seedance-2-mini",
            "first_frame_model": "seedance-2-mini",
            "reference_image_model": "seedance-2-mini",
            "edit_model": "wan2.6-flash",
            "default_aspect_ratio": "9:16",
            "default_duration": 6,
            "quality": "720p",
            "first_frame_aspect_ratio": "16:9",
            "first_frame_duration": 5,
            "first_frame_quality": "720p",
            "reference_image_aspect_ratio": "16:9",
            "reference_image_duration": 5,
            "reference_image_quality": "720p",
            "edit_resolution": "1080p",
            "edit_duration": 5,
            "edit_audio": True,
            "edit_watermark": False,
        },
        "oss": {
            "enabled": False,
            "endpoint": "",
            "bucket": "",
            "access_key_id": "",
            "access_key_secret": "",
            "object_prefix": "deerflow/media-inputs",
            "signed_url_expires_seconds": 21600,
        },
        "llm": {
            "provider": "",
            "base_url": "",
            "api_key": "",
            "model": "",
        },
    }


class IntegrationsConfigStore:
    def __init__(self, base_dir: Path | None = None) -> None:
        self._base_dir = base_dir
        self._lock = threading.RLock()

    def _config_path(self, user_id: str) -> Path:
        safe_user_id = make_safe_user_id(user_id)
        if self._base_dir is not None:
            return self._base_dir / "users" / safe_user_id / "integrations" / "config.json"
        return get_paths().user_dir(safe_user_id) / "integrations" / "config.json"

    def load(self, user_id: str) -> dict[str, Any]:
        path = self._config_path(user_id)
        with self._lock:
            if not path.exists():
                return create_empty_integrations_config()
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                return create_empty_integrations_config()
            config = create_empty_integrations_config()
            if isinstance(data, dict):
                _deep_update(config, data)
            return config

    def save(self, user_id: str, config: dict[str, Any]) -> dict[str, Any]:
        path = self._config_path(user_id)
        with self._lock:
            path.parent.mkdir(parents=True, exist_ok=True)
            next_config = deepcopy(create_empty_integrations_config())
            _deep_update(next_config, config)
            tmp = path.with_suffix(f".{uuid.uuid4().hex}.tmp")
            tmp.write_text(json.dumps(next_config, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(path)
            return next_config


def public_integrations_config(config: dict[str, Any]) -> dict[str, Any]:
    public = deepcopy(config)
    for key in ("ragflow", "fastgpt", "image_generation", "video_generation", "llm"):
        section = public.get(key)
        if isinstance(section, dict):
            api_key = section.get("api_key")
            section["has_api_key"] = bool(isinstance(api_key, str) and api_key.strip())
            section["api_key"] = ""
    oss_section = public.get("oss")
    if isinstance(oss_section, dict):
        secret = oss_section.get("access_key_secret")
        oss_section["has_access_key_secret"] = bool(isinstance(secret, str) and secret.strip())
        oss_section["access_key_secret"] = ""
    return public


def _deep_update(target: dict[str, Any], source: dict[str, Any]) -> None:
    for key, value in source.items():
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            _deep_update(target[key], value)
        else:
            target[key] = value


_store_instance: IntegrationsConfigStore | None = None
_store_lock = threading.Lock()


def get_integrations_config_store() -> IntegrationsConfigStore:
    global _store_instance
    if _store_instance is not None:
        return _store_instance
    with _store_lock:
        if _store_instance is None:
            _store_instance = IntegrationsConfigStore()
    return _store_instance
