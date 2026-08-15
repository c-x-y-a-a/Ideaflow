import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import { useI18n } from "@/core/i18n/hooks";

import { analyzeAsset, deleteAsset, fetchAssets, uploadAsset } from "./api";
import type { AssetListParams, UploadAssetPayload } from "./types";

export function useAssets(params?: AssetListParams) {
  return useQuery({
    queryKey: ["asset-library", "assets", params],
    queryFn: () => fetchAssets(params),
  });
}

export function useUploadAsset() {
  const queryClient = useQueryClient();
  const { t } = useI18n();
  return useMutation({
    mutationFn: (payload: UploadAssetPayload) => uploadAsset(payload),
    onSuccess: () => {
      toast.success(t.assetLibrary.upload.success);
      void queryClient.invalidateQueries({
        queryKey: ["asset-library", "assets"],
      });
    },
    onError: (error: Error) => {
      toast.error(`${t.assetLibrary.errors.upload}: ${error.message}`);
    },
  });
}

export function useDeleteAsset() {
  const queryClient = useQueryClient();
  const { t } = useI18n();
  return useMutation({
    mutationFn: (assetId: string) => deleteAsset(assetId),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: ["asset-library", "assets"],
      });
    },
    onError: (error: Error) => {
      toast.error(`${t.assetLibrary.errors.delete}: ${error.message}`);
    },
  });
}

export function useAnalyzeAsset() {
  const queryClient = useQueryClient();
  const { t } = useI18n();
  return useMutation({
    mutationFn: (assetId: string) => analyzeAsset(assetId),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: ["asset-library", "assets"],
      });
    },
    onError: (error: Error) => {
      toast.error(
        `${t.assetLibrary.errors.analyze ?? "Failed to analyze asset"}: ${error.message}`,
      );
    },
  });
}
