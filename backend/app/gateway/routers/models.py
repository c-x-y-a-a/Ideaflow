from pathlib import Path
from typing import Any

import yaml
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.gateway.deps import get_config
from deerflow.config.app_config import AppConfig, reload_app_config

router = APIRouter(prefix="/api", tags=["models"])


class ModelResponse(BaseModel):
    """Response model for model information."""

    name: str = Field(..., description="Unique identifier for the model")
    model: str = Field(..., description="Actual provider model identifier")
    display_name: str | None = Field(None, description="Human-readable name")
    description: str | None = Field(None, description="Model description")
    supports_thinking: bool = Field(default=False, description="Whether model supports thinking mode")
    supports_reasoning_effort: bool = Field(default=False, description="Whether model supports reasoning effort")


class TokenUsageResponse(BaseModel):
    """Token usage display configuration."""

    enabled: bool = Field(default=False, description="Whether token usage display is enabled")


class ModelsListResponse(BaseModel):
    """Response model for listing all models."""

    models: list[ModelResponse]
    token_usage: TokenUsageResponse


class ModelConfigResponse(ModelResponse):
    use: str
    protocol: str | None = None
    preset: str | None = None
    api_base: str | None = None
    base_url: str | None = None
    use_responses_api: bool | None = None
    output_version: str | None = None
    has_api_key: bool = False
    supports_vision: bool = False
    extra: dict[str, Any] = Field(default_factory=dict)


class ModelsConfigResponse(BaseModel):
    models: list[ModelConfigResponse]
    default_model_name: str | None = None
    config_path: str


class ModelConfigPayload(BaseModel):
    name: str = Field(..., min_length=1)
    display_name: str | None = None
    description: str | None = None
    use: str = Field(..., min_length=1)
    protocol: str | None = None
    preset: str | None = None
    model: str = Field(..., min_length=1)
    api_base: str | None = None
    base_url: str | None = None
    use_responses_api: bool | None = None
    output_version: str | None = None
    api_key: str | None = None
    supports_thinking: bool = False
    supports_reasoning_effort: bool = False
    supports_vision: bool = False


class ModelConfigUpsertRequest(BaseModel):
    original_name: str | None = None
    model: ModelConfigPayload
    make_default: bool = False


@router.get(
    "/models",
    response_model=ModelsListResponse,
    summary="List All Models",
    description="Retrieve a list of all available AI models configured in the system.",
)
async def list_models(config: AppConfig = Depends(get_config)) -> ModelsListResponse:
    """List all available models from configuration.

    Returns model information suitable for frontend display,
    excluding sensitive fields like API keys and internal configuration.

    Returns:
        A list of all configured models with their metadata and token usage display settings.

    Example Response:
        ```json
        {
            "models": [
                {
                    "name": "gpt-4",
                    "model": "gpt-4",
                    "display_name": "GPT-4",
                    "description": "OpenAI GPT-4 model",
                    "supports_thinking": false,
                    "supports_reasoning_effort": false
                },
                {
                    "name": "claude-3-opus",
                    "model": "claude-3-opus",
                    "display_name": "Claude 3 Opus",
                    "description": "Anthropic Claude 3 Opus model",
                    "supports_thinking": true,
                    "supports_reasoning_effort": false
                }
            ],
            "token_usage": {
                "enabled": true
            }
        }
        ```
    """
    models = [
        ModelResponse(
            name=model.name,
            model=model.model,
            display_name=model.display_name,
            description=model.description,
            supports_thinking=model.supports_thinking,
            supports_reasoning_effort=model.supports_reasoning_effort,
        )
        for model in config.models
    ]
    return ModelsListResponse(
        models=models,
        token_usage=TokenUsageResponse(enabled=config.token_usage.enabled),
    )


@router.get("/models/config", response_model=ModelsConfigResponse)
async def get_models_config(config: AppConfig = Depends(get_config)) -> ModelsConfigResponse:
    resolved_path = AppConfig.resolve_config_path()
    return ModelsConfigResponse(
        models=[_model_config_response(model) for model in config.models],
        default_model_name=config.models[0].name if config.models else None,
        config_path=str(resolved_path),
    )


@router.put("/models/config", response_model=ModelsConfigResponse)
async def upsert_model_config(body: ModelConfigUpsertRequest) -> ModelsConfigResponse:
    resolved_path = AppConfig.resolve_config_path()
    raw_config = _load_raw_config(resolved_path)
    models = raw_config.get("models")
    if not isinstance(models, list):
        models = []
        raw_config["models"] = models

    original_name = body.original_name or body.model.name
    existing_index = next(
        (
            index
            for index, candidate in enumerate(models)
            if isinstance(candidate, dict) and candidate.get("name") == original_name
        ),
        None,
    )
    existing = models[existing_index] if existing_index is not None and isinstance(models[existing_index], dict) else {}
    next_model = {
        **existing,
        "name": body.model.name.strip(),
        "display_name": body.model.display_name,
        "description": body.model.description,
        "use": body.model.use.strip(),
        "model": body.model.model.strip(),
        "supports_thinking": body.model.supports_thinking,
        "supports_reasoning_effort": body.model.supports_reasoning_effort,
        "supports_vision": body.model.supports_vision,
    }
    _set_optional_model_value(next_model, "protocol", body.model.protocol)
    _set_optional_model_value(next_model, "preset", body.model.preset)
    _set_optional_model_value(next_model, "api_base", body.model.api_base)
    _set_optional_model_value(next_model, "base_url", body.model.base_url)
    _set_optional_model_value(next_model, "output_version", body.model.output_version)
    if body.model.use_responses_api is None:
        next_model.pop("use_responses_api", None)
    else:
        next_model["use_responses_api"] = body.model.use_responses_api
    if body.model.api_key is not None and body.model.api_key.strip():
        next_model["api_key"] = body.model.api_key.strip()
    elif "api_key" in existing:
        next_model["api_key"] = existing["api_key"]

    if existing_index is None:
        models.append(next_model)
        existing_index = len(models) - 1
    else:
        models[existing_index] = next_model

    if body.make_default and existing_index > 0:
        selected = models.pop(existing_index)
        models.insert(0, selected)

    _save_raw_config(resolved_path, raw_config)
    next_config = reload_app_config(str(resolved_path))
    return ModelsConfigResponse(
        models=[_model_config_response(model) for model in next_config.models],
        default_model_name=next_config.models[0].name if next_config.models else None,
        config_path=str(resolved_path),
    )


@router.get(
    "/models/{model_name}",
    response_model=ModelResponse,
    summary="Get Model Details",
    description="Retrieve detailed information about a specific AI model by its name.",
)
async def get_model(model_name: str, config: AppConfig = Depends(get_config)) -> ModelResponse:
    """Get a specific model by name.

    Args:
        model_name: The unique name of the model to retrieve.

    Returns:
        Model information if found.

    Raises:
        HTTPException: 404 if model not found.

    Example Response:
        ```json
        {
            "name": "gpt-4",
            "display_name": "GPT-4",
            "description": "OpenAI GPT-4 model",
            "supports_thinking": false
        }
        ```
    """
    model = config.get_model_config(model_name)
    if model is None:
        raise HTTPException(status_code=404, detail=f"Model '{model_name}' not found")

    return ModelResponse(
        name=model.name,
        model=model.model,
        display_name=model.display_name,
        description=model.description,
        supports_thinking=model.supports_thinking,
        supports_reasoning_effort=model.supports_reasoning_effort,
    )


def _model_config_response(model: Any) -> ModelConfigResponse:
    extra = dict(getattr(model, "model_extra", None) or {})
    api_key = extra.pop("api_key", None)
    api_base = extra.pop("api_base", None)
    base_url = extra.pop("base_url", None)
    protocol = extra.pop("protocol", None)
    preset = extra.pop("preset", None)
    extra.pop("openai_api_key", None)
    return ModelConfigResponse(
        name=model.name,
        model=model.model,
        display_name=model.display_name,
        description=model.description,
        use=model.use,
        protocol=protocol if isinstance(protocol, str) else None,
        preset=preset if isinstance(preset, str) else None,
        api_base=api_base if isinstance(api_base, str) else None,
        base_url=base_url if isinstance(base_url, str) else None,
        use_responses_api=model.use_responses_api,
        output_version=model.output_version,
        has_api_key=bool(isinstance(api_key, str) and api_key.strip()),
        supports_thinking=model.supports_thinking,
        supports_reasoning_effort=model.supports_reasoning_effort,
        supports_vision=model.supports_vision,
        extra={key: value for key, value in extra.items() if "api_key" not in key.lower()},
    )


def _load_raw_config(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as file:
        data = yaml.safe_load(file) or {}
    if not isinstance(data, dict):
        raise HTTPException(status_code=500, detail="config.yaml must contain a YAML object")
    return data


def _save_raw_config(path: Path, data: dict[str, Any]) -> None:
    with path.open("w", encoding="utf-8") as file:
        yaml.safe_dump(data, file, allow_unicode=True, sort_keys=False)


def _set_optional_model_value(model: dict[str, Any], key: str, value: str | None) -> None:
    if value is not None and value.strip():
        model[key] = value.strip()
    else:
        model.pop(key, None)
