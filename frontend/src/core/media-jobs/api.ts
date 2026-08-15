import { fetch } from "@/core/api/fetcher";
import { getBackendBaseURL } from "@/core/config";

export type MediaJobStatus = "queued" | "running" | "succeeded" | "failed";

export type MediaJob = {
  id: string;
  thread_id: string;
  kind: "video_generation" | "video_edit" | "video_first_frame";
  title: string;
  status: MediaJobStatus;
  progress_label: string;
  parameters: Record<string, unknown>;
  artifacts: string[];
  provider_task?: Record<string, unknown>;
  error?: string;
  created_at: string;
  updated_at: string;
  started_at?: string;
  completed_at?: string;
  duration_ms?: number;
};

export async function getMediaJob(jobId: string): Promise<MediaJob> {
  const response = await fetch(
    `${getBackendBaseURL()}/api/media-jobs/${encodeURIComponent(jobId)}`,
  );
  if (!response.ok) {
    throw new Error(`Failed to load media job: ${response.status}`);
  }
  return (await response.json()) as MediaJob;
}

