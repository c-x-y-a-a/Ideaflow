from __future__ import annotations

from typing import Any


class ToapisVideoAdapterError(ValueError):
    pass


class Seedance2MiniVideoAdapter:
    """Payload adapter for ToAPIs seedance-2-mini video generation."""

    _MODEL = "seedance-2-mini"
    _ASPECT_RATIOS = {"21:9", "16:9", "4:3", "1:1", "3:4", "9:16", "adaptive"}
    _RESOLUTIONS = {"480p", "720p"}
    _MIN_DURATION = 4
    _MAX_DURATION = 15

    @classmethod
    def matches(cls, model: str) -> bool:
        return model.strip().lower() == cls._MODEL

    @classmethod
    def build_text_to_video_payload(
        cls,
        *,
        model: str,
        prompt: str,
        duration_seconds: int,
        aspect_ratio: str | None,
        resolution: str | None,
    ) -> dict[str, Any]:
        return {
            "model": cls._model(model),
            "prompt": prompt,
            "duration": cls._duration(duration_seconds),
            "aspect_ratio": cls._aspect_ratio(aspect_ratio),
            "resolution": cls._resolution(resolution),
        }

    @classmethod
    def build_image_to_video_payload(
        cls,
        *,
        model: str,
        prompt: str,
        image_url: str,
        duration_seconds: int,
        aspect_ratio: str | None,
        resolution: str | None,
        reference_images: list[str] | None = None,
    ) -> dict[str, Any]:
        payload = cls.build_text_to_video_payload(
            model=model,
            prompt=prompt,
            duration_seconds=duration_seconds,
            aspect_ratio=aspect_ratio,
            resolution=resolution,
        )
        image_roles = [{"url": image_url, "role": "first_frame"}]
        if reference_images:
            image_roles.extend({"url": url, "role": "reference_image"} for url in reference_images[:4])
        payload["image_with_roles"] = image_roles
        return payload

    @classmethod
    def build_reference_to_video_payload(
        cls,
        *,
        model: str,
        prompt: str,
        reference_image_urls: list[str],
        duration_seconds: int,
        aspect_ratio: str | None,
        resolution: str | None,
    ) -> dict[str, Any]:
        payload = cls.build_text_to_video_payload(
            model=model,
            prompt=prompt,
            duration_seconds=duration_seconds,
            aspect_ratio=aspect_ratio,
            resolution=resolution,
        )
        payload["image_with_roles"] = [{"url": url, "role": "reference_image"} for url in reference_image_urls[:4]]
        return payload

    @classmethod
    def _model(cls, model: str) -> str:
        value = model.strip().lower()
        if value != cls._MODEL:
            raise ToapisVideoAdapterError("Only seedance-2-mini is currently adapted for ToAPIs video generation.")
        return value

    @classmethod
    def _duration(cls, duration_seconds: int) -> int:
        value = int(duration_seconds)
        if cls._MIN_DURATION <= value <= cls._MAX_DURATION:
            return value
        raise ToapisVideoAdapterError("seedance-2-mini duration_seconds must be an integer from 4 to 15.")

    @classmethod
    def _resolution(cls, resolution: str | None) -> str:
        value = (resolution or "720p").strip().lower()
        if value in cls._RESOLUTIONS:
            return value
        raise ToapisVideoAdapterError('seedance-2-mini resolution must be "480p" or "720p".')

    @classmethod
    def _aspect_ratio(cls, aspect_ratio: str | None) -> str:
        value = (aspect_ratio or "9:16").strip()
        if value in cls._ASPECT_RATIOS:
            return value
        raise ToapisVideoAdapterError("seedance-2-mini aspect_ratio must be one of: 21:9, 16:9, 4:3, 1:1, 3:4, 9:16, adaptive.")


class Veo3VideoAdapter:
    """Payload adapter for ToAPIs Veo3 / Veo3.1 models."""

    _ASPECT_RATIOS = {"16:9", "9:16"}
    _RESOLUTIONS = {"720p", "1080p", "4k"}

    @classmethod
    def matches(cls, model: str) -> bool:
        return model.strip().lower().startswith("veo3")

    @classmethod
    def build_text_to_video_payload(
        cls,
        *,
        model: str,
        prompt: str,
        duration_seconds: int,
        aspect_ratio: str | None,
        resolution: str | None,
    ) -> dict[str, Any]:
        return {
            "model": model,
            "prompt": prompt,
            "duration": cls._duration(duration_seconds),
            "aspect_ratio": cls._aspect_ratio(aspect_ratio),
            "metadata": {
                "resolution": cls._resolution(resolution),
                "enable_gif": False,
            },
        }

    @classmethod
    def build_image_to_video_payload(
        cls,
        *,
        model: str,
        prompt: str,
        image_url: str,
        duration_seconds: int,
        aspect_ratio: str | None,
        resolution: str | None,
        reference_images: list[str] | None = None,
    ) -> dict[str, Any]:
        payload = cls.build_text_to_video_payload(
            model=model,
            prompt=prompt,
            duration_seconds=duration_seconds,
            aspect_ratio=aspect_ratio,
            resolution=resolution,
        )
        payload["image_urls"] = [image_url]
        if reference_images:
            payload["image_urls"].extend(reference_images[:1])
        payload["metadata"]["generation_type"] = "frame"
        return payload

    @classmethod
    def build_reference_to_video_payload(
        cls,
        *,
        model: str,
        prompt: str,
        reference_image_urls: list[str],
        duration_seconds: int,
        aspect_ratio: str | None,
        resolution: str | None,
    ) -> dict[str, Any]:
        payload = cls.build_text_to_video_payload(
            model=model,
            prompt=prompt,
            duration_seconds=duration_seconds,
            aspect_ratio=aspect_ratio,
            resolution=resolution,
        )
        payload["image_urls"] = reference_image_urls[:3]
        payload["metadata"]["generation_type"] = "reference"
        return payload

    @classmethod
    def _duration(cls, duration_seconds: int) -> int:
        if int(duration_seconds) != 8:
            raise ToapisVideoAdapterError("Veo3 / Veo3.1 video models only support 8 seconds. Change duration to 8 seconds or choose another model.")
        return 8

    @classmethod
    def _resolution(cls, resolution: str | None) -> str:
        value = (resolution or "720p").strip().lower()
        return value if value in cls._RESOLUTIONS else "720p"

    @classmethod
    def _aspect_ratio(cls, aspect_ratio: str | None) -> str:
        value = (aspect_ratio or "16:9").strip()
        return value if value in cls._ASPECT_RATIOS else "16:9"


class GrokVideoAdapter:
    """Payload adapter for ToAPIs Grok Video models."""

    _ASPECT_RATIOS = {"16:9", "9:16", "3:2", "2:3", "1:1"}
    _RESOLUTIONS = {"480p", "720p"}

    @classmethod
    def matches(cls, model: str) -> bool:
        return model.strip().lower().startswith("grok-video")

    @classmethod
    def build_text_to_video_payload(
        cls,
        *,
        model: str,
        prompt: str,
        duration_seconds: int,
        aspect_ratio: str | None,
        resolution: str | None,
    ) -> dict[str, Any]:
        return {
            "model": model,
            "prompt": prompt,
            "duration": cls._duration(duration_seconds),
            "resolution": cls._resolution(resolution),
            "aspect_ratio": cls._aspect_ratio(aspect_ratio),
        }

    @classmethod
    def build_image_to_video_payload(
        cls,
        *,
        model: str,
        prompt: str,
        image_url: str,
        duration_seconds: int,
        aspect_ratio: str | None,
        resolution: str | None,
        reference_images: list[str] | None = None,
    ) -> dict[str, Any]:
        payload = cls.build_text_to_video_payload(
            model=model,
            prompt=prompt,
            duration_seconds=duration_seconds,
            aspect_ratio=aspect_ratio,
            resolution=resolution,
        )
        payload["image"] = image_url
        if reference_images:
            payload["reference_images"] = reference_images[:7]
        return payload

    @classmethod
    def build_reference_to_video_payload(
        cls,
        *,
        model: str,
        prompt: str,
        reference_image_urls: list[str],
        duration_seconds: int,
        aspect_ratio: str | None,
        resolution: str | None,
    ) -> dict[str, Any]:
        payload = cls.build_text_to_video_payload(
            model=model,
            prompt=prompt,
            duration_seconds=duration_seconds,
            aspect_ratio=aspect_ratio,
            resolution=resolution,
        )
        payload["reference_images"] = reference_image_urls[:8]
        return payload

    @classmethod
    def _duration(cls, duration_seconds: int) -> int:
        return min(max(int(duration_seconds), 1), 15)

    @classmethod
    def _resolution(cls, resolution: str | None) -> str:
        value = (resolution or "720p").strip().lower()
        return value if value in cls._RESOLUTIONS else "720p"

    @classmethod
    def _aspect_ratio(cls, aspect_ratio: str | None) -> str:
        value = (aspect_ratio or "16:9").strip()
        return value if value in cls._ASPECT_RATIOS else "16:9"


_VIDEO_ADAPTERS = (Seedance2MiniVideoAdapter, Veo3VideoAdapter, GrokVideoAdapter)


def build_text_to_video_payload(
    *,
    model: str,
    prompt: str,
    duration_seconds: int,
    aspect_ratio: str | None,
    resolution: str | None,
) -> dict[str, Any] | None:
    for adapter in _VIDEO_ADAPTERS:
        if adapter.matches(model):
            return adapter.build_text_to_video_payload(
                model=model,
                prompt=prompt,
                duration_seconds=duration_seconds,
                aspect_ratio=aspect_ratio,
                resolution=resolution,
            )
    return None


def build_image_to_video_payload(
    *,
    model: str,
    prompt: str,
    image_url: str,
    duration_seconds: int,
    aspect_ratio: str | None,
    resolution: str | None,
    reference_images: list[str] | None = None,
) -> dict[str, Any] | None:
    for adapter in _VIDEO_ADAPTERS:
        if adapter.matches(model):
            return adapter.build_image_to_video_payload(
                model=model,
                prompt=prompt,
                image_url=image_url,
                duration_seconds=duration_seconds,
                aspect_ratio=aspect_ratio,
                resolution=resolution,
                reference_images=reference_images,
            )
    return None


def build_reference_to_video_payload(
    *,
    model: str,
    prompt: str,
    reference_image_urls: list[str],
    duration_seconds: int,
    aspect_ratio: str | None,
    resolution: str | None,
) -> dict[str, Any] | None:
    for adapter in _VIDEO_ADAPTERS:
        if adapter.matches(model):
            return adapter.build_reference_to_video_payload(
                model=model,
                prompt=prompt,
                reference_image_urls=reference_image_urls,
                duration_seconds=duration_seconds,
                aspect_ratio=aspect_ratio,
                resolution=resolution,
            )
    return None
