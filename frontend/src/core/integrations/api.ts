import { throwGatewayApiError } from "@/core/api/errors";
import { fetch } from "@/core/api/fetcher";

import type {
  IntegrationsConfig,
  IntegrationsConfigPayload,
} from "./types";

const INTEGRATIONS_CONFIG_URL = "/api/integrations/config";

export async function fetchIntegrationsConfig(): Promise<IntegrationsConfig> {
  const response = await fetch(INTEGRATIONS_CONFIG_URL);
  if (!response.ok) {
    await throwGatewayApiError(
      response,
      `Failed to load integrations config: ${response.statusText}`,
    );
  }
  return response.json();
}

export async function updateIntegrationsConfig(
  payload: IntegrationsConfigPayload,
): Promise<IntegrationsConfig> {
  const response = await fetch(INTEGRATIONS_CONFIG_URL, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    await throwGatewayApiError(
      response,
      `Failed to update integrations config: ${response.statusText}`,
    );
  }
  return response.json();
}
