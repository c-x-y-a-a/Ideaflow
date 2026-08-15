"use client";

import { SlidersHorizontalIcon, VideoIcon } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import type { HumanInputRequest } from "@/core/messages/human-input";

type VideoGenerationConfirmation = {
  mode?: string;
  prompt?: string;
  negative_prompt?: string;
  style_preset?: string;
  aspect_ratio?: string;
  duration_seconds?: string | number;
  model?: string;
  resolution?: string;
  source_video?: string;
  first_frame_image?: string;
  reference_images?: string[];
  audio_setting?: string;
  prompt_extend?: boolean;
  watermark?: boolean;
  seed?: string | number;
};

const MODE_LABELS: Record<string, string> = {
  text_to_video: "文生视频",
  first_frame_to_video: "首帧生视频",
  image_to_video: "图生视频",
  reference_image_to_video: "参考图生视频",
  video_edit: "视频编辑",
};

const FIELD_LABELS = {
  prompt: ["视频提示词", "最终提示词", "提示词", "prompt", "final prompt"],
  negative_prompt: ["负面提示词", "negative prompt", "avoid"],
  style_preset: ["风格", "风格预设", "style", "style preset"],
  aspect_ratio: ["画幅比例", "宽高比", "比例", "aspect ratio", "ratio"],
  duration_seconds: ["视频时长", "时长", "duration", "duration seconds"],
  model: ["模型", "model"],
  resolution: ["分辨率", "清晰度", "resolution", "quality"],
  source_video: ["源视频", "source video", "video url"],
  first_frame_image: ["首帧图片", "首帧", "first frame", "first frame image"],
  reference_images: ["参考图", "参考图片", "reference images"],
  audio_setting: ["音频", "音频设置", "audio", "audio setting"],
  seed: ["seed", "随机种子"],
};

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function readString(value: unknown) {
  if (typeof value === "string" && value.trim()) {
    return value.trim();
  }
  return undefined;
}

function readStringOrNumber(value: unknown) {
  if (typeof value === "number" && Number.isFinite(value)) {
    return value;
  }
  return readString(value);
}

function readBoolean(value: unknown) {
  return typeof value === "boolean" ? value : undefined;
}

function readStringList(value: unknown) {
  if (!Array.isArray(value)) {
    return undefined;
  }
  const items = value
    .map((item) => (typeof item === "string" ? item.trim() : ""))
    .filter(Boolean);
  return items.length > 0 ? items : undefined;
}

function readFromMetadata(
  metadata: Record<string, unknown> | undefined,
): VideoGenerationConfirmation | null {
  const nested = metadata?.video_generation_confirmation;
  const payload = isRecord(nested)
    ? nested
    : isRecord(metadata) && metadata.kind === "video_generation_confirmation"
      ? metadata
      : null;

  if (!payload) {
    return null;
  }

  return {
    mode: readString(payload.mode),
    prompt: readString(payload.prompt),
    negative_prompt: readString(payload.negative_prompt),
    style_preset: readString(payload.style_preset),
    aspect_ratio:
      readString(payload.aspect_ratio) ?? readString(payload.ratio),
    duration_seconds:
      readStringOrNumber(payload.duration_seconds) ??
      readStringOrNumber(payload.duration),
    model: readString(payload.model),
    resolution:
      readString(payload.resolution) ?? readString(payload.quality),
    source_video:
      readString(payload.source_video) ?? readString(payload.video_url),
    first_frame_image: readString(payload.first_frame_image),
    reference_images: readStringList(payload.reference_images),
    audio_setting: readString(payload.audio_setting),
    prompt_extend: readBoolean(payload.prompt_extend),
    watermark: readBoolean(payload.watermark),
    seed: readStringOrNumber(payload.seed),
  };
}

function escapeRegExp(value: string) {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function cleanLineValue(value: string) {
  return value
    .replace(/^[`"'“”‘’\s]+|[`"'“”‘’\s]+$/g, "")
    .replace(/\*\*/g, "")
    .trim();
}

function extractLineValue(text: string, labels: string[]) {
  const labelPattern = labels.map(escapeRegExp).join("|");
  const pattern = new RegExp(
    `(?:^|\\n)\\s*(?:[-*]\\s*)?(?:\\*\\*)?(?:${labelPattern})(?:\\*\\*)?\\s*[:：]\\s*([^\\n]+)`,
    "i",
  );
  const match = text.match(pattern);
  return match?.[1] ? cleanLineValue(match[1]) : undefined;
}

function splitMaybeList(value: string | undefined) {
  if (!value) {
    return undefined;
  }
  const items = value
    .split(/[,，;；]/)
    .map((item) => item.trim())
    .filter(Boolean);
  return items.length > 1 ? items : [value];
}

function isLikelyVideoConfirmation(request: HumanInputRequest) {
  const text = [request.title, request.context, request.question]
    .filter(Boolean)
    .join("\n")
    .toLowerCase();
  const optionText = (request.options ?? [])
    .map((option) => `${option.label} ${option.value}`)
    .join("\n")
    .toLowerCase();

  return (
    request.clarification_type === "risk_confirmation" &&
    (text.includes("video") || text.includes("视频")) &&
    (optionText.includes("确认") ||
      optionText.includes("生成") ||
      optionText.includes("confirm"))
  );
}

function readFromText(request: HumanInputRequest) {
  if (!isLikelyVideoConfirmation(request)) {
    return null;
  }

  const text = [request.context, request.question].filter(Boolean).join("\n");
  return {
    prompt: extractLineValue(text, FIELD_LABELS.prompt),
    negative_prompt: extractLineValue(text, FIELD_LABELS.negative_prompt),
    style_preset: extractLineValue(text, FIELD_LABELS.style_preset),
    aspect_ratio: extractLineValue(text, FIELD_LABELS.aspect_ratio),
    duration_seconds: extractLineValue(text, FIELD_LABELS.duration_seconds),
    model: extractLineValue(text, FIELD_LABELS.model),
    resolution: extractLineValue(text, FIELD_LABELS.resolution),
    source_video: extractLineValue(text, FIELD_LABELS.source_video),
    first_frame_image: extractLineValue(text, FIELD_LABELS.first_frame_image),
    reference_images: splitMaybeList(
      extractLineValue(text, FIELD_LABELS.reference_images),
    ),
    audio_setting: extractLineValue(text, FIELD_LABELS.audio_setting),
    seed: extractLineValue(text, FIELD_LABELS.seed),
  } satisfies VideoGenerationConfirmation;
}

function hasMeaningfulData(confirmation: VideoGenerationConfirmation) {
  return Object.values(confirmation).some((value) =>
    Array.isArray(value) ? value.length > 0 : value !== undefined,
  );
}

export function extractVideoGenerationConfirmation(
  request: HumanInputRequest,
) {
  const metadataConfirmation = readFromMetadata(request.metadata);
  const textConfirmation = readFromText(request);
  const confirmation = {
    ...(textConfirmation ?? {}),
    ...(metadataConfirmation ?? {}),
  };

  return hasMeaningfulData(confirmation) ? confirmation : null;
}

function formatDuration(value: string | number | undefined) {
  if (value === undefined) {
    return undefined;
  }
  const text = String(value).trim();
  if (!text) {
    return undefined;
  }
  return /秒|s(ec(onds?)?)?$/i.test(text) ? text : `${text} 秒`;
}

function formatBoolean(value: boolean | undefined) {
  if (value === undefined) {
    return undefined;
  }
  return value ? "是" : "否";
}

function Field({ label, value }: { label: string; value?: string | number }) {
  if (value === undefined || String(value).trim() === "") {
    return null;
  }
  return (
    <div className="bg-background rounded-md border px-3 py-2">
      <div className="text-muted-foreground text-[11px]">{label}</div>
      <div className="text-foreground mt-0.5 truncate text-sm font-medium">
        {value}
      </div>
    </div>
  );
}

export function VideoGenerationConfirmationCard({
  confirmation,
}: {
  confirmation: VideoGenerationConfirmation;
}) {
  const mode = confirmation.mode
    ? (MODE_LABELS[confirmation.mode] ?? confirmation.mode)
    : "视频生成";
  const referenceImages = confirmation.reference_images ?? [];

  return (
    <div className="border-border bg-secondary/40 rounded-lg border p-3">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-sm font-medium">
          <VideoIcon className="size-4 text-foreground" />
          <span>视频生成参数</span>
        </div>
        <Badge variant="secondary" className="gap-1 rounded-md">
          <SlidersHorizontalIcon className="size-3" />
          {mode}
        </Badge>
      </div>

      <div className="grid gap-2 sm:grid-cols-3">
        <Field label="画幅比例" value={confirmation.aspect_ratio} />
        <Field
          label="视频时长"
          value={formatDuration(confirmation.duration_seconds)}
        />
        <Field label="分辨率" value={confirmation.resolution} />
        <Field label="模型" value={confirmation.model} />
        <Field label="风格" value={confirmation.style_preset} />
        <Field label="音频设置" value={confirmation.audio_setting} />
        <Field label="Prompt 扩展" value={formatBoolean(confirmation.prompt_extend)} />
        <Field label="水印" value={formatBoolean(confirmation.watermark)} />
        <Field label="Seed" value={confirmation.seed} />
      </div>

      {confirmation.prompt ? (
        <div className="mt-3">
          <div className="text-muted-foreground mb-1 text-xs font-medium">
            Prompt
          </div>
          <p className="bg-background max-h-36 overflow-auto rounded-md border px-3 py-2 text-sm leading-6 whitespace-pre-wrap">
            {confirmation.prompt}
          </p>
        </div>
      ) : null}

      {confirmation.negative_prompt ? (
        <div className="mt-3">
          <div className="text-muted-foreground mb-1 text-xs font-medium">
            负面提示词
          </div>
          <p className="bg-background max-h-28 overflow-auto rounded-md border px-3 py-2 text-sm leading-6 whitespace-pre-wrap">
            {confirmation.negative_prompt}
          </p>
        </div>
      ) : null}

      {confirmation.first_frame_image || confirmation.source_video ? (
        <div className="mt-3 grid gap-2 sm:grid-cols-2">
          <Field label="首帧图片" value={confirmation.first_frame_image} />
          <Field label="源视频" value={confirmation.source_video} />
        </div>
      ) : null}

      {referenceImages.length > 0 ? (
        <div className="mt-3">
          <div className="text-muted-foreground mb-1 text-xs font-medium">
            参考图片
          </div>
          <div className="flex flex-wrap gap-1.5">
            {referenceImages.map((image, index) => (
              <Badge
                key={`${image}-${index}`}
                variant="outline"
                className="max-w-full truncate rounded-md"
              >
                {image}
              </Badge>
            ))}
          </div>
        </div>
      ) : null}
    </div>
  );
}
