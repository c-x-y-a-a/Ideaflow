export type CreativeImportJobStatus =
  | "queued"
  | "running"
  | "completed"
  | "failed";

export type CreativeIdeaStatus = "ready" | "ready_with_warnings";

export type CreativeLibrary = {
  id: string;
  user_id: string;
  name: string;
  description: string;
  enabled: boolean;
  external: Record<string, unknown>;
  createdAt: string;
  updatedAt: string;
};

export type CreativeLibraryListResponse = {
  items: CreativeLibrary[];
};

export type CreativeImportJob = {
  id: string;
  user_id: string;
  library_id: string;
  source_url: string;
  status: CreativeImportJobStatus;
  stage: string;
  error: string | null;
  idea_id: string | null;
  tags: string[];
  notes: string | null;
  createdAt: string;
  updatedAt: string;
  completedAt: string | null;
};

export type CreativeAsset = {
  type: string;
  path: string;
  metadata: Record<string, unknown>;
};

export type CreativeChunk = {
  id: string;
  idea_id: string;
  library_id: string;
  content: string;
  metadata: Record<string, unknown>;
};

export type CreativeIdea = {
  id: string;
  user_id: string;
  library_id: string;
  source_url: string;
  title: string;
  platform: string;
  status: CreativeIdeaStatus;
  tags: string[];
  hook: string;
  pain_point: string;
  viral_points: string[];
  script_structure: string[];
  visual_style: string;
  audio_style: string;
  target_audience: string;
  replicable_template: string;
  summary: string;
  analysis: Record<string, unknown>;
  external: Record<string, unknown>;
  asset_dir: string;
  createdAt: string;
  updatedAt: string;
};

export type CreativeIdeaDetail = CreativeIdea & {
  chunks: CreativeChunk[];
  assets: CreativeAsset[];
};

export type CreativeIdeaListResponse = {
  items: CreativeIdea[];
};

export type CreativeSearchResult = {
  idea: CreativeIdea;
  chunks: CreativeChunk[];
};

export type CreativeSearchResponse = {
  items: CreativeSearchResult[];
};

export type CreativeImportUrlPayload = {
  url: string;
  library_id?: string;
  process_now?: boolean;
  download_video?: boolean;
  tags?: string[];
  notes?: string | null;
};

export type CreativeImportUrlResponse = {
  job: CreativeImportJob;
  idea?: CreativeIdeaDetail | null;
};

export type CreativeCreateLibraryPayload = {
  name: string;
  description?: string;
  knowledge_backend?: "local" | "ragflow" | "fastgpt";
  external_dataset_id?: string | null;
  enabled?: boolean;
};
