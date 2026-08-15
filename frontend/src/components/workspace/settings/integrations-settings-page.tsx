"use client";

import { ExternalLinkIcon, PlusIcon, SaveIcon } from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { useI18n } from "@/core/i18n/hooks";
import {
  useIntegrationsConfig,
  useUpdateIntegrationsConfig,
} from "@/core/integrations/hooks";
import type { IntegrationsConfigPayload } from "@/core/integrations/types";
import { useModelsConfig, useUpsertModelConfig } from "@/core/models/hooks";
import { cn } from "@/lib/utils";

import { SettingsSection } from "./settings-section";

const NEW_MODEL_NAME = "__new_model__";
const OPENAI_COMPAT_USE = "deerflow.models.patched_openai:PatchedChatOpenAI";
const ANTHROPIC_USE = "langchain_anthropic:ChatAnthropic";
const TOAPIS_MODEL_DOC_URL =
  "https://docs.toapis.com/docs/cn/api-reference/videos/seedance-2/generation";
const TOAPIS_VIDEO_EDIT_DOC_URL =
  "https://docs.toapis.com/docs/cn/api-reference/videos/wan2.6/generation";
const VIDEO_MODEL_OPTIONS = [
  { value: "seedance-2-mini", label: "Seedance 2 Mini" },
];
const VIDEO_ASPECT_RATIO_OPTIONS = [
  "21:9",
  "16:9",
  "4:3",
  "1:1",
  "3:4",
  "9:16",
  "adaptive",
];
const VIDEO_DURATION_OPTIONS = Array.from({ length: 12 }, (_, index) =>
  String(index + 4),
);
const VIDEO_RESOLUTION_OPTIONS = ["480p", "720p"];
const VIDEO_EDIT_MODEL_OPTIONS = [
  { value: "wan2.6-flash", label: "Wan2.6 Flash" },
];
const VIDEO_EDIT_RESOLUTION_OPTIONS = ["720p", "1080p"];
const VIDEO_EDIT_DURATION_OPTIONS = ["5", "10", "15"];

type LlmProtocol =
  | "openai-compatible"
  | "openai-responses"
  | "anthropic-messages";

function inferLlmProtocol(model: {
  protocol?: string | null;
  use?: string;
  use_responses_api?: boolean | null;
}): LlmProtocol {
  if (
    model.protocol === "openai-compatible" ||
    model.protocol === "openai-responses" ||
    model.protocol === "anthropic-messages"
  ) {
    return model.protocol;
  }
  if (model.use_responses_api) {
    return "openai-responses";
  }
  const use = model.use ?? "";
  if (use.includes("anthropic")) {
    return "anthropic-messages";
  }
  if (use.includes("openai") || use.includes("deepseek")) {
    return "openai-compatible";
  }
  return "openai-compatible";
}

function normalizeVideoModel(value: string | null | undefined) {
  const model = (value ?? "").trim().toLowerCase();
  return VIDEO_MODEL_OPTIONS.some((option) => option.value === model)
    ? model
    : "seedance-2-mini";
}

function normalizeVideoAspectRatio(
  value: string | null | undefined,
  fallback: string,
) {
  const ratio = (value ?? "").trim();
  return VIDEO_ASPECT_RATIO_OPTIONS.includes(ratio) ? ratio : fallback;
}

function normalizeVideoDuration(
  value: number | string | null | undefined,
  fallback: string,
) {
  const duration = Number.parseInt(String(value ?? ""), 10);
  return duration >= 4 && duration <= 15 ? String(duration) : fallback;
}

function normalizeVideoResolution(
  value: string | null | undefined,
  fallback: string,
) {
  const resolution = (value ?? "").trim().toLowerCase();
  return VIDEO_RESOLUTION_OPTIONS.includes(resolution) ? resolution : fallback;
}

function normalizeVideoEditModel(value: string | null | undefined) {
  const model = (value ?? "").trim().toLowerCase();
  return VIDEO_EDIT_MODEL_OPTIONS.some((option) => option.value === model)
    ? model
    : "wan2.6-flash";
}

function normalizeVideoEditResolution(
  value: string | null | undefined,
  fallback: string,
) {
  const resolution = (value ?? "").trim().toLowerCase();
  return VIDEO_EDIT_RESOLUTION_OPTIONS.includes(resolution)
    ? resolution
    : fallback;
}

function normalizeVideoEditDuration(
  value: number | string | null | undefined,
  fallback: string,
) {
  const duration = String(value ?? "").trim();
  return VIDEO_EDIT_DURATION_OPTIONS.includes(duration) ? duration : fallback;
}

export function IntegrationsSettingsPage() {
  const { t } = useI18n();
  const copy = t.settings.integrations;
  const configQuery = useIntegrationsConfig();
  const updateConfig = useUpdateIntegrationsConfig();
  const modelsQuery = useModelsConfig();
  const upsertModel = useUpsertModelConfig();
  const [fastgptEnabled, setFastgptEnabled] = useState(false);
  const [fastgptBaseUrl, setFastgptBaseUrl] = useState("");
  const [fastgptApiKey, setFastgptApiKey] = useState("");
  const [fastgptDefaultDatasetId, setFastgptDefaultDatasetId] = useState("");
  const [fastgptSearchLimit, setFastgptSearchLimit] = useState("5000");
  const [fastgptSimilarity, setFastgptSimilarity] = useState("0.2");
  const [fastgptSearchMode, setFastgptSearchMode] = useState("embedding");
  const [fastgptUsingRerank, setFastgptUsingRerank] = useState(false);
  const [fastgptVectorModel, setFastgptVectorModel] = useState("");
  const [fastgptAgentModel, setFastgptAgentModel] = useState("");
  const [fastgptVlmModel, setFastgptVlmModel] = useState("");
  const [fastgptTrainingType, setFastgptTrainingType] = useState("chunk");
  const [fastgptChunkSettingMode, setFastgptChunkSettingMode] =
    useState("auto");
  const [imageGenerationEnabled, setImageGenerationEnabled] = useState(false);
  const [imageGenerationBaseUrl, setImageGenerationBaseUrl] = useState("");
  const [imageGenerationApiKey, setImageGenerationApiKey] = useState("");
  const [imageGenerationModel, setImageGenerationModel] = useState("");
  const [imageGenerationDefaultSize, setImageGenerationDefaultSize] =
    useState("1024x1024");
  const [imageGenerationQuality, setImageGenerationQuality] = useState("");
  const [videoGenerationEnabled, setVideoGenerationEnabled] = useState(false);
  const [videoGenerationBaseUrl, setVideoGenerationBaseUrl] = useState("");
  const [videoGenerationApiKey, setVideoGenerationApiKey] = useState("");
  const [videoGenerationModel, setVideoGenerationModel] =
    useState("seedance-2-mini");
  const [videoGenerationFirstFrameModel, setVideoGenerationFirstFrameModel] =
    useState("seedance-2-mini");
  const [
    videoGenerationReferenceImageModel,
    setVideoGenerationReferenceImageModel,
  ] = useState("seedance-2-mini");
  const [videoGenerationEditModel, setVideoGenerationEditModel] =
    useState("wan2.6-flash");
  const [
    videoGenerationDefaultAspectRatio,
    setVideoGenerationDefaultAspectRatio,
  ] = useState("9:16");
  const [videoGenerationDefaultDuration, setVideoGenerationDefaultDuration] =
    useState("6");
  const [videoGenerationQuality, setVideoGenerationQuality] = useState("720p");
  const [
    videoGenerationFirstFrameAspectRatio,
    setVideoGenerationFirstFrameAspectRatio,
  ] = useState("16:9");
  const [
    videoGenerationFirstFrameDuration,
    setVideoGenerationFirstFrameDuration,
  ] = useState("5");
  const [
    videoGenerationFirstFrameQuality,
    setVideoGenerationFirstFrameQuality,
  ] = useState("720p");
  const [
    videoGenerationReferenceImageAspectRatio,
    setVideoGenerationReferenceImageAspectRatio,
  ] = useState("16:9");
  const [
    videoGenerationReferenceImageDuration,
    setVideoGenerationReferenceImageDuration,
  ] = useState("5");
  const [
    videoGenerationReferenceImageQuality,
    setVideoGenerationReferenceImageQuality,
  ] = useState("720p");
  const [videoGenerationEditResolution, setVideoGenerationEditResolution] =
    useState("1080p");
  const [videoGenerationEditDuration, setVideoGenerationEditDuration] =
    useState("5");
  const [videoGenerationEditAudio, setVideoGenerationEditAudio] =
    useState(true);
  const [videoGenerationEditWatermark, setVideoGenerationEditWatermark] =
    useState(false);
  const [selectedModelName, setSelectedModelName] = useState<string | null>(
    null,
  );
  const [modelName, setModelName] = useState("");
  const [modelDisplayName, setModelDisplayName] = useState("");
  const [modelProtocol, setModelProtocol] =
    useState<LlmProtocol>("openai-compatible");
  const [modelIdentifier, setModelIdentifier] = useState("");
  const [modelApiBase, setModelApiBase] = useState("");
  const [modelOutputVersion, setModelOutputVersion] = useState("");
  const [modelApiKey, setModelApiKey] = useState("");
  const [modelSupportsThinking, setModelSupportsThinking] = useState(false);
  const [modelSupportsReasoningEffort, setModelSupportsReasoningEffort] =
    useState(false);
  const [modelSupportsVision, setModelSupportsVision] = useState(false);
  const [modelMakeDefault, setModelMakeDefault] = useState(false);
  const models = useMemo(
    () => modelsQuery.data?.models ?? [],
    [modelsQuery.data?.models],
  );
  const selectedModel = selectedModelName
    ? (models.find((model) => model.name === selectedModelName) ?? null)
    : null;

  useEffect(() => {
    const config = configQuery.data;
    if (!config) {
      return;
    }
    setFastgptEnabled(config.fastgpt.enabled);
    setFastgptBaseUrl(config.fastgpt.base_url);
    setFastgptApiKey("");
    setFastgptDefaultDatasetId(config.fastgpt.default_dataset_id || "");
    setFastgptSearchLimit(String(config.fastgpt.search_limit || 5000));
    setFastgptSimilarity(String(config.fastgpt.similarity ?? 0.2));
    setFastgptSearchMode(config.fastgpt.search_mode || "embedding");
    setFastgptUsingRerank(Boolean(config.fastgpt.using_rerank));
    setFastgptVectorModel(config.fastgpt.vector_model);
    setFastgptAgentModel(config.fastgpt.agent_model);
    setFastgptVlmModel(config.fastgpt.vlm_model);
    setFastgptTrainingType(config.fastgpt.training_type || "chunk");
    setFastgptChunkSettingMode(config.fastgpt.chunk_setting_mode || "auto");
    setImageGenerationEnabled(config.image_generation.enabled);
    setImageGenerationBaseUrl(config.image_generation.base_url);
    setImageGenerationApiKey("");
    setImageGenerationModel(config.image_generation.model);
    setImageGenerationDefaultSize(
      config.image_generation.default_size || "1024x1024",
    );
    setImageGenerationQuality(config.image_generation.quality);
    setVideoGenerationEnabled(config.video_generation.enabled);
    setVideoGenerationBaseUrl(config.video_generation.base_url);
    setVideoGenerationApiKey("");
    setVideoGenerationModel(normalizeVideoModel(config.video_generation.model));
    setVideoGenerationFirstFrameModel(
      normalizeVideoModel(config.video_generation.first_frame_model),
    );
    setVideoGenerationReferenceImageModel(
      normalizeVideoModel(config.video_generation.reference_image_model),
    );
    setVideoGenerationEditModel(
      normalizeVideoEditModel(config.video_generation.edit_model),
    );
    setVideoGenerationDefaultAspectRatio(
      normalizeVideoAspectRatio(
        config.video_generation.default_aspect_ratio,
        "9:16",
      ),
    );
    setVideoGenerationDefaultDuration(
      normalizeVideoDuration(config.video_generation.default_duration, "6"),
    );
    setVideoGenerationQuality(
      normalizeVideoResolution(config.video_generation.quality, "720p"),
    );
    setVideoGenerationFirstFrameAspectRatio(
      normalizeVideoAspectRatio(
        config.video_generation.first_frame_aspect_ratio,
        "16:9",
      ),
    );
    setVideoGenerationFirstFrameDuration(
      normalizeVideoDuration(config.video_generation.first_frame_duration, "5"),
    );
    setVideoGenerationFirstFrameQuality(
      normalizeVideoResolution(
        config.video_generation.first_frame_quality,
        "720p",
      ),
    );
    setVideoGenerationReferenceImageAspectRatio(
      normalizeVideoAspectRatio(
        config.video_generation.reference_image_aspect_ratio,
        "16:9",
      ),
    );
    setVideoGenerationReferenceImageDuration(
      normalizeVideoDuration(
        config.video_generation.reference_image_duration,
        "5",
      ),
    );
    setVideoGenerationReferenceImageQuality(
      normalizeVideoResolution(
        config.video_generation.reference_image_quality,
        "720p",
      ),
    );
    setVideoGenerationEditResolution(
      normalizeVideoEditResolution(
        config.video_generation.edit_resolution,
        "1080p",
      ),
    );
    setVideoGenerationEditDuration(
      normalizeVideoEditDuration(config.video_generation.edit_duration, "5"),
    );
    setVideoGenerationEditAudio(Boolean(config.video_generation.edit_audio));
    setVideoGenerationEditWatermark(
      Boolean(config.video_generation.edit_watermark),
    );
  }, [configQuery.data]);

  useEffect(() => {
    if (!selectedModelName && models[0]) {
      setSelectedModelName(models[0].name);
    }
  }, [models, selectedModelName]);

  useEffect(() => {
    if (!selectedModel) {
      return;
    }
    setModelName(selectedModel.name);
    setModelDisplayName(selectedModel.display_name ?? "");
    const nextProtocol = inferLlmProtocol(selectedModel);
    const nextBaseUrl = selectedModel.api_base ?? selectedModel.base_url ?? "";
    setModelProtocol(nextProtocol);
    setModelIdentifier(selectedModel.model);
    setModelApiBase(nextBaseUrl);
    setModelOutputVersion(selectedModel.output_version ?? "");
    setModelApiKey("");
    setModelSupportsThinking(Boolean(selectedModel.supports_thinking));
    setModelSupportsReasoningEffort(
      Boolean(selectedModel.supports_reasoning_effort),
    );
    setModelSupportsVision(Boolean(selectedModel.supports_vision));
    setModelMakeDefault(
      selectedModel.name === modelsQuery.data?.default_model_name,
    );
  }, [modelsQuery.data?.default_model_name, selectedModel]);

  const saveIntegrations = () => {
    const payload: IntegrationsConfigPayload = {
      fastgpt: {
        enabled: fastgptEnabled,
        base_url: fastgptBaseUrl.trim(),
        api_key: fastgptApiKey.trim(),
        default_dataset_id: fastgptDefaultDatasetId.trim(),
        search_limit: Number.parseInt(fastgptSearchLimit, 10) || 5000,
        similarity: Number.parseFloat(fastgptSimilarity) || 0.2,
        search_mode: fastgptSearchMode.trim() || "embedding",
        using_rerank: fastgptUsingRerank,
        vector_model: fastgptVectorModel.trim(),
        agent_model: fastgptAgentModel.trim(),
        vlm_model: fastgptVlmModel.trim(),
        training_type: fastgptTrainingType.trim() || "chunk",
        chunk_setting_mode: fastgptChunkSettingMode.trim() || "auto",
      },
      image_generation: {
        enabled: imageGenerationEnabled,
        base_url: imageGenerationBaseUrl.trim(),
        api_key: imageGenerationApiKey.trim(),
        model: imageGenerationModel.trim(),
        default_size: imageGenerationDefaultSize.trim() || "1024x1024",
        quality: imageGenerationQuality.trim(),
      },
      video_generation: {
        enabled: videoGenerationEnabled,
        base_url: videoGenerationBaseUrl.trim(),
        api_key: videoGenerationApiKey.trim(),
        model: normalizeVideoModel(videoGenerationModel),
        first_frame_model: normalizeVideoModel(videoGenerationFirstFrameModel),
        reference_image_model: normalizeVideoModel(
          videoGenerationReferenceImageModel,
        ),
        edit_model: normalizeVideoEditModel(videoGenerationEditModel),
        default_aspect_ratio: normalizeVideoAspectRatio(
          videoGenerationDefaultAspectRatio,
          "9:16",
        ),
        default_duration:
          Number.parseInt(
            normalizeVideoDuration(videoGenerationDefaultDuration, "6"),
            10,
          ) || 6,
        quality: normalizeVideoResolution(videoGenerationQuality, "720p"),
        first_frame_aspect_ratio: normalizeVideoAspectRatio(
          videoGenerationFirstFrameAspectRatio,
          "16:9",
        ),
        first_frame_duration:
          Number.parseInt(
            normalizeVideoDuration(videoGenerationFirstFrameDuration, "5"),
            10,
          ) || 5,
        first_frame_quality: normalizeVideoResolution(
          videoGenerationFirstFrameQuality,
          "720p",
        ),
        reference_image_aspect_ratio: normalizeVideoAspectRatio(
          videoGenerationReferenceImageAspectRatio,
          "16:9",
        ),
        reference_image_duration:
          Number.parseInt(
            normalizeVideoDuration(videoGenerationReferenceImageDuration, "5"),
            10,
          ) || 5,
        reference_image_quality: normalizeVideoResolution(
          videoGenerationReferenceImageQuality,
          "720p",
        ),
        edit_resolution: normalizeVideoEditResolution(
          videoGenerationEditResolution,
          "1080p",
        ),
        edit_duration:
          Number.parseInt(
            normalizeVideoEditDuration(videoGenerationEditDuration, "5"),
            10,
          ) || 5,
        edit_audio: videoGenerationEditAudio,
        edit_watermark: videoGenerationEditWatermark,
      },
      llm: {
        provider: "",
        base_url: "",
        api_key: "",
        model: "",
      },
    };
    updateConfig.mutate(payload);
  };

  const applyLlmProtocol = (protocol: LlmProtocol) => {
    setModelProtocol(protocol);
    if (protocol === "anthropic-messages") {
      setModelOutputVersion("");
      return;
    }
    if (protocol === "openai-responses") {
      setModelOutputVersion((current) => current || "responses/v1");
      return;
    }
    setModelOutputVersion("");
  };

  const startNewModel = () => {
    setSelectedModelName(NEW_MODEL_NAME);
    setModelName("");
    setModelDisplayName("");
    setModelProtocol("openai-compatible");
    setModelIdentifier("");
    setModelApiBase("");
    setModelOutputVersion("");
    setModelApiKey("");
    setModelSupportsThinking(false);
    setModelSupportsReasoningEffort(false);
    setModelSupportsVision(false);
    setModelMakeDefault(models.length === 0);
  };

  const saveModel = () => {
    const nextModelName = modelName.trim();
    const resolvedUse =
      modelProtocol === "anthropic-messages"
        ? ANTHROPIC_USE
        : OPENAI_COMPAT_USE;
    const useResponsesApi = modelProtocol === "openai-responses";
    const endpoint = modelApiBase.trim();
    upsertModel.mutate(
      {
        original_name: selectedModel?.name ?? null,
        model: {
          name: nextModelName,
          display_name: modelDisplayName.trim() || null,
          description: selectedModel?.description ?? null,
          use: resolvedUse,
          protocol: modelProtocol,
          preset: null,
          model: modelIdentifier.trim(),
          api_base: null,
          base_url: endpoint || null,
          use_responses_api: useResponsesApi,
          output_version:
            modelProtocol === "openai-responses"
              ? modelOutputVersion.trim() || "responses/v1"
              : null,
          api_key: modelApiKey.trim() || null,
          supports_thinking: modelSupportsThinking,
          supports_reasoning_effort: modelSupportsReasoningEffort,
          supports_vision: modelSupportsVision,
        },
        make_default: modelMakeDefault,
      },
      { onSuccess: () => setSelectedModelName(nextModelName) },
    );
  };

  return (
    <div className="flex flex-col gap-8">
      <SettingsSection
        title={copy.fastgpt.title}
        description={copy.fastgpt.description}
      >
        <div className="flex max-w-xl flex-col gap-3">
          <label className="flex items-center justify-between gap-3 rounded-lg border p-3 text-sm">
            <span>{copy.fastgpt.enabled}</span>
            <Switch
              checked={fastgptEnabled}
              onCheckedChange={setFastgptEnabled}
            />
          </label>
          <Input
            value={fastgptBaseUrl}
            onChange={(event) => setFastgptBaseUrl(event.target.value)}
            placeholder={copy.fastgpt.baseUrl}
          />
          <div className="flex items-center gap-2">
            <Input
              type="password"
              value={fastgptApiKey}
              onChange={(event) => setFastgptApiKey(event.target.value)}
              placeholder={
                configQuery.data?.fastgpt.has_api_key
                  ? copy.fastgpt.apiKeyExists
                  : copy.fastgpt.apiKey
              }
            />
            <Badge variant="outline">
              {configQuery.data?.fastgpt.has_api_key
                ? copy.status.configured
                : copy.status.notConfigured}
            </Badge>
          </div>
          <Input
            value={fastgptDefaultDatasetId}
            onChange={(event) => setFastgptDefaultDatasetId(event.target.value)}
            placeholder={copy.fastgpt.defaultDatasetId}
          />
          <div className="grid gap-3 sm:grid-cols-3">
            <Input
              value={fastgptSearchLimit}
              onChange={(event) => setFastgptSearchLimit(event.target.value)}
              placeholder={copy.fastgpt.searchLimit}
            />
            <Input
              value={fastgptSimilarity}
              onChange={(event) => setFastgptSimilarity(event.target.value)}
              placeholder={copy.fastgpt.similarity}
            />
            <Input
              value={fastgptSearchMode}
              onChange={(event) => setFastgptSearchMode(event.target.value)}
              placeholder={copy.fastgpt.searchMode}
            />
          </div>
          <label className="flex items-center justify-between gap-3 rounded-lg border p-3 text-sm">
            <span>{copy.fastgpt.usingRerank}</span>
            <Switch
              checked={fastgptUsingRerank}
              onCheckedChange={setFastgptUsingRerank}
            />
          </label>
          <div className="grid gap-3 sm:grid-cols-3">
            <Input
              value={fastgptVectorModel}
              onChange={(event) => setFastgptVectorModel(event.target.value)}
              placeholder={copy.fastgpt.vectorModel}
            />
            <Input
              value={fastgptAgentModel}
              onChange={(event) => setFastgptAgentModel(event.target.value)}
              placeholder={copy.fastgpt.agentModel}
            />
            <Input
              value={fastgptVlmModel}
              onChange={(event) => setFastgptVlmModel(event.target.value)}
              placeholder={copy.fastgpt.vlmModel}
            />
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <Input
              value={fastgptTrainingType}
              onChange={(event) => setFastgptTrainingType(event.target.value)}
              placeholder={copy.fastgpt.trainingType}
            />
            <Input
              value={fastgptChunkSettingMode}
              onChange={(event) =>
                setFastgptChunkSettingMode(event.target.value)
              }
              placeholder={copy.fastgpt.chunkSettingMode}
            />
          </div>
        </div>
      </SettingsSection>

      <SettingsSection
        title={copy.imageGeneration.title}
        description={copy.imageGeneration.description}
      >
        <div className="flex max-w-xl flex-col gap-3">
          <a
            href={TOAPIS_MODEL_DOC_URL}
            target="_blank"
            rel="noreferrer"
            className="inline-flex w-fit items-center gap-1 text-sm text-blue-600 hover:underline"
          >
            查看 ToAPIs 模型说明和能力列表
            <ExternalLinkIcon className="size-3.5" />
          </a>
          <label className="flex items-center justify-between gap-3 rounded-lg border p-3 text-sm">
            <span>{copy.imageGeneration.enabled}</span>
            <Switch
              checked={imageGenerationEnabled}
              onCheckedChange={setImageGenerationEnabled}
            />
          </label>
          <Input
            value={imageGenerationBaseUrl}
            onChange={(event) => setImageGenerationBaseUrl(event.target.value)}
            placeholder={copy.imageGeneration.baseUrl}
          />
          <div className="flex items-center gap-2">
            <Input
              type="password"
              value={imageGenerationApiKey}
              onChange={(event) => setImageGenerationApiKey(event.target.value)}
              placeholder={
                configQuery.data?.image_generation.has_api_key
                  ? copy.imageGeneration.apiKeyExists
                  : copy.imageGeneration.apiKey
              }
            />
            <Badge variant="outline">
              {configQuery.data?.image_generation.has_api_key
                ? copy.status.configured
                : copy.status.notConfigured}
            </Badge>
          </div>
          <Input
            value={imageGenerationModel}
            onChange={(event) => setImageGenerationModel(event.target.value)}
            placeholder={copy.imageGeneration.model}
          />
          <div className="grid gap-3 sm:grid-cols-2">
            <Input
              value={imageGenerationDefaultSize}
              onChange={(event) =>
                setImageGenerationDefaultSize(event.target.value)
              }
              placeholder={copy.imageGeneration.defaultSize}
            />
            <Input
              value={imageGenerationQuality}
              onChange={(event) =>
                setImageGenerationQuality(event.target.value)
              }
              placeholder={copy.imageGeneration.quality}
            />
          </div>
        </div>
      </SettingsSection>

      <SettingsSection
        title={copy.videoGeneration.title}
        description={copy.videoGeneration.description}
      >
        <div className="flex max-w-xl flex-col gap-3">
          <a
            href={TOAPIS_MODEL_DOC_URL}
            target="_blank"
            rel="noreferrer"
            className="inline-flex w-fit items-center gap-1 text-sm text-blue-600 hover:underline"
          >
            查看 ToAPIs 模型说明和能力列表
            <ExternalLinkIcon className="size-3.5" />
          </a>
          <label className="flex items-center justify-between gap-3 rounded-lg border p-3 text-sm">
            <span>{copy.videoGeneration.enabled}</span>
            <Switch
              checked={videoGenerationEnabled}
              onCheckedChange={setVideoGenerationEnabled}
            />
          </label>
          <Input
            value={videoGenerationBaseUrl}
            onChange={(event) => setVideoGenerationBaseUrl(event.target.value)}
            placeholder={copy.videoGeneration.baseUrl}
          />
          <div className="flex items-center gap-2">
            <Input
              type="password"
              value={videoGenerationApiKey}
              onChange={(event) => setVideoGenerationApiKey(event.target.value)}
              placeholder={
                configQuery.data?.video_generation.has_api_key
                  ? copy.videoGeneration.apiKeyExists
                  : copy.videoGeneration.apiKey
              }
            />
            <Badge variant="outline">
              {configQuery.data?.video_generation.has_api_key
                ? copy.status.configured
                : copy.status.notConfigured}
            </Badge>
          </div>
          <div className="space-y-3 rounded-lg border p-3">
            <div className="text-sm font-medium">
              {copy.videoGeneration.textToVideo}
            </div>
            <Select
              value={videoGenerationModel}
              onValueChange={setVideoGenerationModel}
            >
              <SelectTrigger className="w-full">
                <SelectValue placeholder={copy.videoGeneration.model} />
              </SelectTrigger>
              <SelectContent>
                {VIDEO_MODEL_OPTIONS.map((option) => (
                  <SelectItem key={option.value} value={option.value}>
                    {option.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <div className="grid gap-3 sm:grid-cols-3">
              <Select
                value={videoGenerationDefaultAspectRatio}
                onValueChange={setVideoGenerationDefaultAspectRatio}
              >
                <SelectTrigger className="w-full">
                  <SelectValue
                    placeholder={copy.videoGeneration.defaultAspectRatio}
                  />
                </SelectTrigger>
                <SelectContent>
                  {VIDEO_ASPECT_RATIO_OPTIONS.map((ratio) => (
                    <SelectItem key={ratio} value={ratio}>
                      {ratio}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <Select
                value={videoGenerationDefaultDuration}
                onValueChange={setVideoGenerationDefaultDuration}
              >
                <SelectTrigger className="w-full">
                  <SelectValue
                    placeholder={copy.videoGeneration.defaultDuration}
                  />
                </SelectTrigger>
                <SelectContent>
                  {VIDEO_DURATION_OPTIONS.map((duration) => (
                    <SelectItem key={duration} value={duration}>
                      {duration}s
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <Select
                value={videoGenerationQuality}
                onValueChange={setVideoGenerationQuality}
              >
                <SelectTrigger className="w-full">
                  <SelectValue placeholder={copy.videoGeneration.quality} />
                </SelectTrigger>
                <SelectContent>
                  {VIDEO_RESOLUTION_OPTIONS.map((resolution) => (
                    <SelectItem key={resolution} value={resolution}>
                      {resolution}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          </div>
          <div className="space-y-3 rounded-lg border p-3">
            <div className="text-sm font-medium">
              {copy.videoGeneration.firstFrameToVideo}
            </div>
            <Select
              value={videoGenerationFirstFrameModel}
              onValueChange={setVideoGenerationFirstFrameModel}
            >
              <SelectTrigger className="w-full">
                <SelectValue
                  placeholder={copy.videoGeneration.firstFrameModel}
                />
              </SelectTrigger>
              <SelectContent>
                {VIDEO_MODEL_OPTIONS.map((option) => (
                  <SelectItem key={option.value} value={option.value}>
                    {option.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <div className="grid gap-3 sm:grid-cols-3">
              <Select
                value={videoGenerationFirstFrameAspectRatio}
                onValueChange={setVideoGenerationFirstFrameAspectRatio}
              >
                <SelectTrigger className="w-full">
                  <SelectValue
                    placeholder={copy.videoGeneration.firstFrameAspectRatio}
                  />
                </SelectTrigger>
                <SelectContent>
                  {VIDEO_ASPECT_RATIO_OPTIONS.map((ratio) => (
                    <SelectItem key={ratio} value={ratio}>
                      {ratio}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <Select
                value={videoGenerationFirstFrameDuration}
                onValueChange={setVideoGenerationFirstFrameDuration}
              >
                <SelectTrigger className="w-full">
                  <SelectValue
                    placeholder={copy.videoGeneration.firstFrameDuration}
                  />
                </SelectTrigger>
                <SelectContent>
                  {VIDEO_DURATION_OPTIONS.map((duration) => (
                    <SelectItem key={duration} value={duration}>
                      {duration}s
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <Select
                value={videoGenerationFirstFrameQuality}
                onValueChange={setVideoGenerationFirstFrameQuality}
              >
                <SelectTrigger className="w-full">
                  <SelectValue
                    placeholder={copy.videoGeneration.firstFrameQuality}
                  />
                </SelectTrigger>
                <SelectContent>
                  {VIDEO_RESOLUTION_OPTIONS.map((resolution) => (
                    <SelectItem key={resolution} value={resolution}>
                      {resolution}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          </div>
          <div className="space-y-3 rounded-lg border p-3">
            <div className="text-sm font-medium">
              {copy.videoGeneration.referenceImageToVideo}
            </div>
            <Select
              value={videoGenerationReferenceImageModel}
              onValueChange={setVideoGenerationReferenceImageModel}
            >
              <SelectTrigger className="w-full">
                <SelectValue
                  placeholder={copy.videoGeneration.referenceImageModel}
                />
              </SelectTrigger>
              <SelectContent>
                {VIDEO_MODEL_OPTIONS.map((option) => (
                  <SelectItem key={option.value} value={option.value}>
                    {option.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <div className="grid gap-3 sm:grid-cols-3">
              <Select
                value={videoGenerationReferenceImageAspectRatio}
                onValueChange={setVideoGenerationReferenceImageAspectRatio}
              >
                <SelectTrigger className="w-full">
                  <SelectValue
                    placeholder={copy.videoGeneration.referenceImageAspectRatio}
                  />
                </SelectTrigger>
                <SelectContent>
                  {VIDEO_ASPECT_RATIO_OPTIONS.map((ratio) => (
                    <SelectItem key={ratio} value={ratio}>
                      {ratio}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <Select
                value={videoGenerationReferenceImageDuration}
                onValueChange={setVideoGenerationReferenceImageDuration}
              >
                <SelectTrigger className="w-full">
                  <SelectValue
                    placeholder={copy.videoGeneration.referenceImageDuration}
                  />
                </SelectTrigger>
                <SelectContent>
                  {VIDEO_DURATION_OPTIONS.map((duration) => (
                    <SelectItem key={duration} value={duration}>
                      {duration}s
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <Select
                value={videoGenerationReferenceImageQuality}
                onValueChange={setVideoGenerationReferenceImageQuality}
              >
                <SelectTrigger className="w-full">
                  <SelectValue
                    placeholder={copy.videoGeneration.referenceImageQuality}
                  />
                </SelectTrigger>
                <SelectContent>
                  {VIDEO_RESOLUTION_OPTIONS.map((resolution) => (
                    <SelectItem key={resolution} value={resolution}>
                      {resolution}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          </div>
          <div className="space-y-3 rounded-lg border p-3">
            <div className="text-sm font-medium">
              {copy.videoGeneration.videoEdit}
            </div>
            <a
              href={TOAPIS_VIDEO_EDIT_DOC_URL}
              target="_blank"
              rel="noreferrer"
              className="inline-flex w-fit items-center gap-1 text-sm text-blue-600 hover:underline"
            >
              查看 Wan2.6 Flash 参数说明
              <ExternalLinkIcon className="size-3.5" />
            </a>
            <Select
              value={videoGenerationEditModel}
              onValueChange={setVideoGenerationEditModel}
            >
              <SelectTrigger className="w-full">
                <SelectValue placeholder={copy.videoGeneration.editModel} />
              </SelectTrigger>
              <SelectContent>
                {VIDEO_EDIT_MODEL_OPTIONS.map((option) => (
                  <SelectItem key={option.value} value={option.value}>
                    {option.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <div className="grid gap-3 sm:grid-cols-2">
              <Select
                value={videoGenerationEditResolution}
                onValueChange={setVideoGenerationEditResolution}
              >
                <SelectTrigger className="w-full">
                  <SelectValue
                    placeholder={copy.videoGeneration.editResolution}
                  />
                </SelectTrigger>
                <SelectContent>
                  {VIDEO_EDIT_RESOLUTION_OPTIONS.map((resolution) => (
                    <SelectItem key={resolution} value={resolution}>
                      {resolution}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <Select
                value={videoGenerationEditDuration}
                onValueChange={setVideoGenerationEditDuration}
              >
                <SelectTrigger className="w-full">
                  <SelectValue placeholder="默认时长" />
                </SelectTrigger>
                <SelectContent>
                  {VIDEO_EDIT_DURATION_OPTIONS.map((duration) => (
                    <SelectItem key={duration} value={duration}>
                      {duration}s
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="grid gap-2 sm:grid-cols-2">
              <label className="flex items-center justify-between gap-2 rounded-lg border p-3 text-sm">
                生成音频
                <Switch
                  checked={videoGenerationEditAudio}
                  onCheckedChange={setVideoGenerationEditAudio}
                />
              </label>
              <label className="flex items-center justify-between gap-2 rounded-lg border p-3 text-sm">
                水印
                <Switch
                  checked={videoGenerationEditWatermark}
                  onCheckedChange={setVideoGenerationEditWatermark}
                />
              </label>
            </div>
          </div>
        </div>
      </SettingsSection>

      <SettingsSection
        title={copy.llm.title}
        description={copy.llm.description}
      >
        <div className="grid gap-4 lg:grid-cols-[220px_minmax(0,1fr)]">
          <div className="flex flex-col gap-2">
            {models.map((model) => (
              <button
                key={model.name}
                type="button"
                onClick={() => setSelectedModelName(model.name)}
                className={cn(
                  "hover:bg-accent/50 rounded-lg border p-3 text-left text-sm transition-colors",
                  selectedModel?.name === model.name
                    ? "border-foreground"
                    : "border-border",
                )}
              >
                <div className="truncate font-medium">
                  {model.display_name || model.name}
                </div>
                <div className="text-muted-foreground truncate text-xs">
                  {model.model}
                </div>
                {model.name === modelsQuery.data?.default_model_name ? (
                  <Badge className="mt-2" variant="outline">
                    {copy.llm.defaultModel}
                  </Badge>
                ) : null}
              </button>
            ))}
            <Button variant="outline" size="sm" onClick={startNewModel}>
              <PlusIcon />
              {copy.llm.addModel}
            </Button>
          </div>
          <div className="flex max-w-xl flex-col gap-3">
            <Input
              value={modelName}
              onChange={(event) => setModelName(event.target.value)}
              placeholder={copy.llm.name}
            />
            <Input
              value={modelDisplayName}
              onChange={(event) => setModelDisplayName(event.target.value)}
              placeholder={copy.llm.displayName}
            />
            <Select
              value={modelProtocol}
              onValueChange={(value) => applyLlmProtocol(value as LlmProtocol)}
            >
              <SelectTrigger className="w-full">
                <SelectValue placeholder="接口格式" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="openai-compatible">
                  OpenAI Compatible
                </SelectItem>
                <SelectItem value="openai-responses">
                  OpenAI Responses
                </SelectItem>
                <SelectItem value="anthropic-messages">
                  Anthropic Messages
                </SelectItem>
              </SelectContent>
            </Select>
            <Input
              value={modelIdentifier}
              onChange={(event) => setModelIdentifier(event.target.value)}
              placeholder={copy.llm.model}
            />
            <Input
              value={modelApiBase}
              onChange={(event) => setModelApiBase(event.target.value)}
              placeholder={copy.llm.baseUrl}
            />
            {modelProtocol === "openai-responses" ? (
              <Input
                value={modelOutputVersion}
                onChange={(event) => setModelOutputVersion(event.target.value)}
                placeholder="Output version, e.g. responses/v1"
              />
            ) : null}
            <div className="flex items-center gap-2">
              <Input
                type="password"
                value={modelApiKey}
                onChange={(event) => setModelApiKey(event.target.value)}
                placeholder={
                  selectedModel?.has_api_key
                    ? copy.llm.apiKeyExists
                    : copy.llm.apiKey
                }
              />
              <Badge variant="outline">
                {selectedModel?.has_api_key
                  ? copy.status.configured
                  : copy.status.notConfigured}
              </Badge>
            </div>
            <div className="grid gap-2 sm:grid-cols-3">
              <label className="flex items-center justify-between gap-2 rounded-lg border p-3 text-sm">
                {copy.llm.supportsThinking}
                <Switch
                  checked={modelSupportsThinking}
                  onCheckedChange={setModelSupportsThinking}
                />
              </label>
              <label className="flex items-center justify-between gap-2 rounded-lg border p-3 text-sm">
                {copy.llm.supportsReasoningEffort}
                <Switch
                  checked={modelSupportsReasoningEffort}
                  onCheckedChange={setModelSupportsReasoningEffort}
                />
              </label>
              <label className="flex items-center justify-between gap-2 rounded-lg border p-3 text-sm">
                {copy.llm.supportsVision}
                <Switch
                  checked={modelSupportsVision}
                  onCheckedChange={setModelSupportsVision}
                />
              </label>
            </div>
            <label className="flex max-w-xs items-center justify-between gap-3 rounded-lg border p-3 text-sm">
              {copy.llm.makeDefault}
              <Switch
                checked={modelMakeDefault}
                onCheckedChange={setModelMakeDefault}
              />
            </label>
            <Button
              className="w-fit"
              onClick={saveModel}
              disabled={
                !modelName.trim() ||
                !modelIdentifier.trim() ||
                upsertModel.isPending
              }
            >
              <SaveIcon />
              {upsertModel.isPending ? t.common.loading : copy.llm.saveModel}
            </Button>
          </div>
        </div>
      </SettingsSection>

      {configQuery.error ? (
        <div className="text-destructive text-sm">
          {copy.loadFailed}: {configQuery.error.message}
        </div>
      ) : null}

      <Button
        className="w-fit"
        onClick={saveIntegrations}
        disabled={updateConfig.isPending || configQuery.isLoading}
      >
        <SaveIcon />
        {updateConfig.isPending ? t.common.loading : t.common.save}
      </Button>
    </div>
  );
}
