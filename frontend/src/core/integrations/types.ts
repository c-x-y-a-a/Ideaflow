export type LlmConfig = {
  provider: string;
  base_url: string;
  api_key: "";
  has_api_key: boolean;
  model: string;
};

export type FastgptConfig = {
  enabled: boolean;
  base_url: string;
  api_key: "";
  has_api_key: boolean;
  default_dataset_id: string;
  search_limit: number;
  similarity: number;
  search_mode: string;
  using_rerank: boolean;
  vector_model: string;
  agent_model: string;
  vlm_model: string;
  training_type: string;
  chunk_setting_mode: string;
};

export type ImageGenerationConfig = {
  enabled: boolean;
  base_url: string;
  api_key: "";
  has_api_key: boolean;
  model: string;
  default_size: string;
  quality: string;
};

export type VideoGenerationConfig = {
  enabled: boolean;
  base_url: string;
  api_key: "";
  has_api_key: boolean;
  model: string;
  first_frame_model: string;
  reference_image_model: string;
  edit_model: string;
  default_aspect_ratio: string;
  default_duration: number;
  quality: string;
  first_frame_aspect_ratio: string;
  first_frame_duration: number;
  first_frame_quality: string;
  reference_image_aspect_ratio: string;
  reference_image_duration: number;
  reference_image_quality: string;
  edit_resolution: string;
  edit_duration: number;
  edit_audio: boolean;
  edit_watermark: boolean;
};

export type IntegrationsConfig = {
  version: string;
  fastgpt: FastgptConfig;
  image_generation: ImageGenerationConfig;
  video_generation: VideoGenerationConfig;
  llm: LlmConfig;
};

export type IntegrationsConfigPayload = {
  fastgpt: Omit<FastgptConfig, "api_key" | "has_api_key"> & {
    api_key?: string;
  };
  image_generation: Omit<ImageGenerationConfig, "api_key" | "has_api_key"> & {
    api_key?: string;
  };
  video_generation: Omit<VideoGenerationConfig, "api_key" | "has_api_key"> & {
    api_key?: string;
  };
  llm: Omit<LlmConfig, "api_key" | "has_api_key"> & {
    api_key?: string;
  };
};
