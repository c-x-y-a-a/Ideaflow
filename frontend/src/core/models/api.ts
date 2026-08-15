import { fetch } from "@/core/api/fetcher";

import { isStaticWebsiteOnly } from "../static-mode";

import type {
  ModelConfigUpsertPayload,
  ModelsConfigResponse,
  ModelsResponse,
} from "./types";

const STATIC_MODELS_RESPONSE: ModelsResponse = {
  models: [],
  token_usage: { enabled: false },
};

export async function loadModels(): Promise<ModelsResponse> {
  if (isStaticWebsiteOnly()) {
    return STATIC_MODELS_RESPONSE;
  }

  const res = await fetch("/api/models");
  const data = (await res.json()) as Partial<ModelsResponse>;
  return {
    models: data.models ?? [],
    token_usage: data.token_usage ?? { enabled: false },
  };
}

export async function loadModelsConfig(): Promise<ModelsConfigResponse> {
  const res = await fetch("/api/models/config");
  if (!res.ok) {
    throw new Error(`Failed to load model config: ${res.statusText}`);
  }
  return res.json();
}

export async function upsertModelConfig(
  payload: ModelConfigUpsertPayload,
): Promise<ModelsConfigResponse> {
  const res = await fetch("/api/models/config", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    throw new Error(`Failed to update model config: ${res.statusText}`);
  }
  return res.json();
}
