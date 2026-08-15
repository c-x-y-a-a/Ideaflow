from __future__ import annotations

import asyncio
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field, field_validator

from app.gateway.integrations_config import (
    get_integrations_config_store,
    public_integrations_config,
)
from deerflow.runtime.user_context import get_effective_user_id

router = APIRouter(prefix="/api/integrations", tags=["integrations"])

_ADAPTED_VIDEO_MODELS = {"seedance-2-mini"}
_ADAPTED_VIDEO_EDIT_MODELS = {"wan2.6-flash"}
_SEEDANCE_VIDEO_ASPECT_RATIOS = {"21:9", "16:9", "4:3", "1:1", "3:4", "9:16", "adaptive"}
_SEEDANCE_VIDEO_RESOLUTIONS = {"480p", "720p"}
_WAN26_FLASH_EDIT_RESOLUTIONS = {"720p", "1080p"}


class RagflowConfigPayload(BaseModel):
    enabled: bool = False
    base_url: str = ""
    api_key: str = ""
    embedding_model: str = ""
    chunk_method: str = "naive"
    chunk_token_num: int = Field(default=512, ge=64, le=8192)


class LlmConfigPayload(BaseModel):
    provider: str = ""
    base_url: str = ""
    api_key: str = ""
    model: str = ""


class FastgptConfigPayload(BaseModel):
    enabled: bool = False
    base_url: str = ""
    api_key: str = ""
    default_dataset_id: str = ""
    search_limit: int = Field(default=5000, ge=1, le=50000)
    similarity: float = Field(default=0.2, ge=0, le=1)
    search_mode: str = "embedding"
    using_rerank: bool = False
    vector_model: str = ""
    agent_model: str = ""
    vlm_model: str = ""
    training_type: str = "chunk"
    chunk_setting_mode: str = "auto"


class ImageGenerationConfigPayload(BaseModel):
    enabled: bool = False
    base_url: str = ""
    api_key: str = ""
    model: str = ""
    default_size: str = "1024x1024"
    quality: str = ""


class VideoGenerationConfigPayload(BaseModel):
    enabled: bool = False
    base_url: str = ""
    api_key: str = ""
    model: str = "seedance-2-mini"
    first_frame_model: str = "seedance-2-mini"
    reference_image_model: str = "seedance-2-mini"
    edit_model: str = "wan2.6-flash"
    default_aspect_ratio: str = "9:16"
    default_duration: int = Field(default=6, ge=4, le=15)
    quality: str = "720p"
    first_frame_aspect_ratio: str = "16:9"
    first_frame_duration: int = Field(default=5, ge=4, le=15)
    first_frame_quality: str = "720p"
    reference_image_aspect_ratio: str = "16:9"
    reference_image_duration: int = Field(default=5, ge=4, le=15)
    reference_image_quality: str = "720p"
    edit_resolution: str = "1080p"
    edit_duration: int = Field(default=5, ge=5, le=15)
    edit_audio: bool = True
    edit_watermark: bool = False

    @field_validator("model", "first_frame_model", "reference_image_model", mode="before")
    @classmethod
    def validate_video_model(cls, value: object) -> str:
        model = str(value or "seedance-2-mini").strip().lower()
        if model in _ADAPTED_VIDEO_MODELS:
            return model
        raise ValueError("video model must be one of: seedance-2-mini")

    @field_validator("edit_model", mode="before")
    @classmethod
    def validate_video_edit_model(cls, value: object) -> str:
        model = str(value or "wan2.6-flash").strip().lower()
        if model in _ADAPTED_VIDEO_EDIT_MODELS:
            return model
        raise ValueError("video edit model must be one of: wan2.6-flash")

    @field_validator("default_aspect_ratio", "first_frame_aspect_ratio", "reference_image_aspect_ratio", mode="before")
    @classmethod
    def validate_video_aspect_ratio(cls, value: object) -> str:
        ratio = str(value or "").strip() or "9:16"
        if ratio in _SEEDANCE_VIDEO_ASPECT_RATIOS:
            return ratio
        raise ValueError("video aspect ratio must be one of: 21:9, 16:9, 4:3, 1:1, 3:4, 9:16, adaptive")

    @field_validator("quality", "first_frame_quality", "reference_image_quality", mode="before")
    @classmethod
    def validate_video_resolution(cls, value: object) -> str:
        resolution = str(value or "720p").strip().lower()
        if resolution in _SEEDANCE_VIDEO_RESOLUTIONS:
            return resolution
        raise ValueError('video resolution must be "480p" or "720p"')

    @field_validator("edit_resolution", mode="before")
    @classmethod
    def validate_video_edit_resolution(cls, value: object) -> str:
        resolution = str(value or "1080p").strip().lower()
        if resolution in _WAN26_FLASH_EDIT_RESOLUTIONS:
            return resolution
        raise ValueError('video edit resolution must be "720p" or "1080p"')

    @field_validator("edit_duration", mode="before")
    @classmethod
    def validate_video_edit_duration(cls, value: object) -> int:
        duration = int(value or 5)
        if duration in {5, 10, 15}:
            return duration
        raise ValueError("video edit duration must be one of: 5, 10, 15")


class OssConfigPayload(BaseModel):
    enabled: bool = False
    endpoint: str = ""
    bucket: str = ""
    access_key_id: str = ""
    access_key_secret: str = ""
    object_prefix: str = "deerflow/media-inputs"
    signed_url_expires_seconds: int = Field(default=21600, ge=300, le=604800)


class IntegrationsConfigPayload(BaseModel):
    ragflow: RagflowConfigPayload = Field(default_factory=RagflowConfigPayload)
    fastgpt: FastgptConfigPayload = Field(default_factory=FastgptConfigPayload)
    image_generation: ImageGenerationConfigPayload = Field(default_factory=ImageGenerationConfigPayload)
    video_generation: VideoGenerationConfigPayload = Field(default_factory=VideoGenerationConfigPayload)
    oss: OssConfigPayload = Field(default_factory=OssConfigPayload)
    llm: LlmConfigPayload = Field(default_factory=LlmConfigPayload)


class PublicRagflowConfig(BaseModel):
    enabled: bool
    base_url: str
    api_key: Literal[""] = ""
    has_api_key: bool
    embedding_model: str
    chunk_method: str
    chunk_token_num: int


class PublicLlmConfig(BaseModel):
    provider: str
    base_url: str
    api_key: Literal[""] = ""
    has_api_key: bool
    model: str


class PublicFastgptConfig(BaseModel):
    enabled: bool
    base_url: str
    api_key: Literal[""] = ""
    has_api_key: bool
    default_dataset_id: str
    search_limit: int
    similarity: float
    search_mode: str
    using_rerank: bool
    vector_model: str
    agent_model: str
    vlm_model: str
    training_type: str
    chunk_setting_mode: str


class PublicImageGenerationConfig(BaseModel):
    enabled: bool
    base_url: str
    api_key: Literal[""] = ""
    has_api_key: bool
    model: str
    default_size: str
    quality: str


class PublicVideoGenerationConfig(BaseModel):
    enabled: bool
    base_url: str
    api_key: Literal[""] = ""
    has_api_key: bool
    model: str
    first_frame_model: str
    reference_image_model: str
    edit_model: str
    default_aspect_ratio: str
    default_duration: int
    quality: str
    first_frame_aspect_ratio: str
    first_frame_duration: int
    first_frame_quality: str
    reference_image_aspect_ratio: str
    reference_image_duration: int
    reference_image_quality: str
    edit_resolution: str
    edit_duration: int
    edit_audio: bool
    edit_watermark: bool


class PublicOssConfig(BaseModel):
    enabled: bool
    endpoint: str
    bucket: str
    access_key_id: str
    access_key_secret: Literal[""] = ""
    has_access_key_secret: bool
    object_prefix: str
    signed_url_expires_seconds: int


class PublicIntegrationsConfig(BaseModel):
    version: str
    ragflow: PublicRagflowConfig
    fastgpt: PublicFastgptConfig
    image_generation: PublicImageGenerationConfig
    video_generation: PublicVideoGenerationConfig
    oss: PublicOssConfig
    llm: PublicLlmConfig


@router.get("/config", response_model=PublicIntegrationsConfig)
async def get_integrations_config() -> PublicIntegrationsConfig:
    user_id = get_effective_user_id()
    config = await asyncio.to_thread(get_integrations_config_store().load, user_id)
    return PublicIntegrationsConfig(**public_integrations_config(config))


@router.put("/config", response_model=PublicIntegrationsConfig)
async def update_integrations_config(body: IntegrationsConfigPayload) -> PublicIntegrationsConfig:
    user_id = get_effective_user_id()
    store = get_integrations_config_store()
    current = await asyncio.to_thread(store.load, user_id)
    update = body.model_dump()
    if not update["ragflow"]["api_key"]:
        update["ragflow"]["api_key"] = current.get("ragflow", {}).get("api_key", "")
    if not update["fastgpt"]["api_key"]:
        update["fastgpt"]["api_key"] = current.get("fastgpt", {}).get("api_key", "")
    if not update["image_generation"]["api_key"]:
        update["image_generation"]["api_key"] = current.get("image_generation", {}).get("api_key", "")
    if not update["video_generation"]["api_key"]:
        update["video_generation"]["api_key"] = current.get("video_generation", {}).get("api_key", "")
    if not update["oss"]["access_key_secret"]:
        update["oss"]["access_key_secret"] = current.get("oss", {}).get("access_key_secret", "")
    if not update["llm"]["api_key"]:
        update["llm"]["api_key"] = current.get("llm", {}).get("api_key", "")
    saved = await asyncio.to_thread(store.save, user_id, update)
    return PublicIntegrationsConfig(**public_integrations_config(saved))
