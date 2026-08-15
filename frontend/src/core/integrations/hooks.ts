import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import { useI18n } from "@/core/i18n/hooks";

import {
  fetchIntegrationsConfig,
  updateIntegrationsConfig,
} from "./api";
import type { IntegrationsConfigPayload } from "./types";

export function useIntegrationsConfig() {
  return useQuery({
    queryKey: ["integrations", "config"],
    queryFn: fetchIntegrationsConfig,
  });
}

export function useUpdateIntegrationsConfig() {
  const queryClient = useQueryClient();
  const { t } = useI18n();
  return useMutation({
    mutationFn: (payload: IntegrationsConfigPayload) =>
      updateIntegrationsConfig(payload),
    onSuccess: () => {
      toast.success(t.settings.integrations.saveSuccess);
      void queryClient.invalidateQueries({
        queryKey: ["integrations", "config"],
      });
    },
    onError: (error: Error) => {
      toast.error(`${t.settings.integrations.saveFailed}: ${error.message}`);
    },
  });
}
