export interface Model {
  id: string;
  name: string;
  model: string;
  display_name: string;
  description?: string | null;
  use?: string;
  protocol?: string | null;
  preset?: string | null;
  api_base?: string | null;
  base_url?: string | null;
  use_responses_api?: boolean | null;
  output_version?: string | null;
  has_api_key?: boolean;
  supports_thinking?: boolean;
  supports_reasoning_effort?: boolean;
  supports_vision?: boolean;
  extra?: Record<string, unknown>;
}

export interface TokenUsageSettings {
  enabled: boolean;
}

export interface ModelsResponse {
  models: Model[];
  token_usage: TokenUsageSettings;
}

export interface ModelsConfigResponse {
  models: Model[];
  default_model_name: string | null;
  config_path: string;
}

export interface ModelConfigPayload {
  name: string;
  display_name?: string | null;
  description?: string | null;
  use: string;
  protocol?: string | null;
  preset?: string | null;
  model: string;
  api_base?: string | null;
  base_url?: string | null;
  use_responses_api?: boolean | null;
  output_version?: string | null;
  api_key?: string | null;
  supports_thinking: boolean;
  supports_reasoning_effort: boolean;
  supports_vision: boolean;
}

export interface ModelConfigUpsertPayload {
  original_name?: string | null;
  model: ModelConfigPayload;
  make_default?: boolean;
}
