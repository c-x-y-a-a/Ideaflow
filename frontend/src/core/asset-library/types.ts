export type AssetType = "image" | "video";

export type AssetItem = {
  id: string;
  user_id: string;
  title: string;
  filename: string;
  asset_type: AssetType;
  category: string;
  tags: string[];
  manual_description: string;
  ai_description: string;
  effective_description: string;
  description_source: "none" | "manual" | "ai" | "mixed";
  analysis_status: "skipped" | "pending" | "done" | "failed";
  analysis_error: string;
  notes: string;
  mime_type: string;
  size_bytes: number;
  preview_url: string;
  createdAt: string;
  updatedAt: string;
};

export type AssetListResponse = {
  items: AssetItem[];
};

export type AssetListParams = {
  q?: string;
  asset_type?: "all" | AssetType;
  category?: string;
  tag?: string;
};

export type UploadAssetPayload = {
  file: File;
  title?: string;
  category?: string;
  tags?: string;
  manual_description?: string;
  notes?: string;
};
