import {
  AlertCircleIcon,
  CheckCircle2Icon,
  Loader2Icon,
  VideoIcon,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import {
  getMediaJob,
  type MediaJob,
  type MediaJobStatus,
} from "@/core/media-jobs/api";
import { cn } from "@/lib/utils";

import { ArtifactFileList } from "../artifacts/artifact-file-list";

const TERMINAL_STATUSES = new Set<MediaJobStatus>(["succeeded", "failed"]);

function statusLabel(status: MediaJobStatus) {
  switch (status) {
    case "queued":
      return "排队中";
    case "running":
      return "生成中";
    case "succeeded":
      return "已完成";
    case "failed":
      return "失败";
  }
}

function formatDuration(durationMs?: number) {
  if (!durationMs || durationMs <= 0) {
    return "";
  }
  const seconds = Math.round(durationMs / 1000);
  if (seconds < 60) {
    return `${seconds} 秒`;
  }
  return `${Math.floor(seconds / 60)} 分 ${seconds % 60} 秒`;
}

export function MediaJobCard({
  initialJob,
  threadId,
}: {
  initialJob: MediaJob;
  threadId: string;
}) {
  const [job, setJob] = useState(initialJob);
  const [loadError, setLoadError] = useState("");

  const isTerminal = TERMINAL_STATUSES.has(job.status);
  const title = job.title || (job.kind === "video_edit" ? "视频编辑任务" : "视频生成任务");
  const duration = formatDuration(job.duration_ms);

  useEffect(() => {
    if (isTerminal) {
      return;
    }

    let disposed = false;
    const refresh = async () => {
      try {
        const nextJob = await getMediaJob(job.id);
        if (!disposed) {
          setJob(nextJob);
          setLoadError("");
        }
      } catch (error) {
        if (!disposed) {
          setLoadError(error instanceof Error ? error.message : "任务状态读取失败");
        }
      }
    };

    void refresh();
    const timer = window.setInterval(refresh, 3000);
    return () => {
      disposed = true;
      window.clearInterval(timer);
    };
  }, [job.id, isTerminal]);

  const parameterSummary = useMemo(() => {
    const parts: string[] = [];
    const p = job.parameters ?? {};
    const model = typeof p.model === "string" ? p.model : "";
    const ratio =
      typeof p.aspect_ratio === "string"
        ? p.aspect_ratio
        : typeof p.ratio === "string"
          ? p.ratio
          : "";
    const resolution =
      typeof p.quality === "string"
        ? p.quality
        : typeof p.resolution === "string"
          ? p.resolution
          : "";
    const duration =
      typeof p.duration_seconds === "number" ? p.duration_seconds : null;
    if (model) parts.push(model);
    if (ratio) parts.push(ratio);
    if (resolution) parts.push(resolution);
    if (duration !== null) parts.push(duration === 0 ? "原时长" : `${duration}s`);
    return parts.join(" / ");
  }, [job.parameters]);

  return (
    <div className="border-border bg-card text-card-foreground w-full rounded-lg border p-4 shadow-sm">
      <div className="flex items-start gap-3">
        <div
          className={cn(
            "mt-0.5 flex size-9 shrink-0 items-center justify-center rounded-md",
            job.status === "failed"
              ? "bg-destructive/10 text-destructive"
              : job.status === "succeeded"
                ? "bg-emerald-500/10 text-emerald-600"
                : "bg-sky-500/10 text-sky-600",
          )}
        >
          {job.status === "failed" ? (
            <AlertCircleIcon className="size-5" />
          ) : job.status === "succeeded" ? (
            <CheckCircle2Icon className="size-5" />
          ) : job.status === "running" ? (
            <Loader2Icon className="size-5 animate-spin" />
          ) : (
            <VideoIcon className="size-5" />
          )}
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <div className="font-medium">{title}</div>
            <span
              className={cn(
                "rounded-full px-2 py-0.5 text-xs",
                job.status === "failed"
                  ? "bg-destructive/10 text-destructive"
                  : job.status === "succeeded"
                    ? "bg-emerald-500/10 text-emerald-700"
                    : "bg-sky-500/10 text-sky-700",
              )}
            >
              {statusLabel(job.status)}
            </span>
          </div>
          <div className="text-muted-foreground mt-1 text-sm">
            {job.progress_label || "正在处理视频任务"}
            {duration ? ` · 用时 ${duration}` : ""}
          </div>
          {parameterSummary && (
            <div className="text-muted-foreground mt-2 text-xs">
              {parameterSummary}
            </div>
          )}
          {(job.error || loadError) && (
            <div className="text-destructive mt-3 text-sm">
              {job.error || loadError}
            </div>
          )}
        </div>
      </div>
      {job.artifacts.length > 0 && (
        <ArtifactFileList
          className="mt-4"
          files={job.artifacts}
          threadId={threadId}
        />
      )}
    </div>
  );
}
