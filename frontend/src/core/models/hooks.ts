import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import { useI18n } from "@/core/i18n/hooks";

import { loadModels, loadModelsConfig, upsertModelConfig } from "./api";
import type { ModelConfigUpsertPayload } from "./types";

export function useModels({ enabled = true }: { enabled?: boolean } = {}) {
  const { data, isLoading, error } = useQuery({
    queryKey: ["models"],
    queryFn: () => loadModels(),
    enabled,
    refetchOnWindowFocus: false,
  });
  return {
    models: data?.models ?? [],
    tokenUsageEnabled: data?.token_usage.enabled ?? false,
    isLoading,
    error,
  };
}

export function useModelsConfig() {
  return useQuery({
    queryKey: ["models", "config"],
    queryFn: loadModelsConfig,
    refetchOnWindowFocus: false,
  });
}

export function useUpsertModelConfig() {
  const queryClient = useQueryClient();
  const { t } = useI18n();
  return useMutation({
    mutationFn: (payload: ModelConfigUpsertPayload) =>
      upsertModelConfig(payload),
    onSuccess: () => {
      toast.success(t.settings.integrations.llm.saveSuccess);
      void queryClient.invalidateQueries({ queryKey: ["models"] });
      void queryClient.invalidateQueries({ queryKey: ["models", "config"] });
    },
    onError: (error: Error) => {
      toast.error(
        `${t.settings.integrations.llm.saveFailed}: ${error.message}`,
      );
    },
  });
}
