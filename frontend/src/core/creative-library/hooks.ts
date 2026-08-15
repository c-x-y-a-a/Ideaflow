import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import { useI18n } from "@/core/i18n/hooks";

import {
  createCreativeLibrary,
  deleteCreativeLibrary,
  deleteCreativeIdea,
  fetchCreativeLibraries,
  fetchCreativeIdea,
  fetchCreativeIdeas,
  fetchCreativeJob,
  importCreativeUrl,
  searchCreativeIdeas,
  type CreativeIdeaListParams,
} from "./api";
import type {
  CreativeCreateLibraryPayload,
  CreativeImportUrlPayload,
} from "./types";

export function useCreativeLibraries() {
  return useQuery({
    queryKey: ["creative-library", "libraries"],
    queryFn: fetchCreativeLibraries,
  });
}

export function useCreateCreativeLibrary() {
  const queryClient = useQueryClient();
  const { t } = useI18n();
  return useMutation({
    mutationFn: (payload: CreativeCreateLibraryPayload) =>
      createCreativeLibrary(payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: ["creative-library", "libraries"],
      });
    },
    onError: (error: Error) => {
      toast.error(`${t.creativeLibrary.errors.createLibrary}: ${error.message}`);
    },
  });
}

export function useDeleteCreativeLibrary() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (libraryId: string) => deleteCreativeLibrary(libraryId),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: ["creative-library", "libraries"],
      });
    },
    onError: (error: Error) => {
      toast.error(`删除知识库连接失败: ${error.message}`);
    },
  });
}

export function useCreativeIdeas(
  params?: CreativeIdeaListParams,
  enabled = true,
) {
  return useQuery({
    queryKey: ["creative-library", "ideas", params],
    queryFn: () => fetchCreativeIdeas(params),
    enabled,
    refetchInterval: 15000,
    refetchIntervalInBackground: false,
  });
}

export function useCreativeIdea(ideaId: string | null | undefined) {
  return useQuery({
    queryKey: ["creative-library", "ideas", ideaId],
    queryFn: () => fetchCreativeIdea(ideaId ?? ""),
    enabled: Boolean(ideaId),
  });
}

export function useCreativeImportJob(jobId: string | null | undefined) {
  return useQuery({
    queryKey: ["creative-library", "jobs", jobId],
    queryFn: () => fetchCreativeJob(jobId ?? ""),
    enabled: Boolean(jobId),
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      return status === "queued" || status === "running" ? 3000 : false;
    },
  });
}

export function useImportCreativeUrl() {
  const queryClient = useQueryClient();
  const { t } = useI18n();
  return useMutation({
    mutationFn: (payload: CreativeImportUrlPayload) => importCreativeUrl(payload),
    onSuccess: () => {
      toast.success(t.creativeLibrary.import.queued);
      void queryClient.invalidateQueries({
        queryKey: ["creative-library", "ideas"],
      });
      void queryClient.invalidateQueries({
        queryKey: ["creative-library", "jobs"],
      });
    },
    onError: (error: Error) => {
      toast.error(`${t.creativeLibrary.errors.import}: ${error.message}`);
    },
  });
}

export function useSearchCreativeIdeas(query: string, tags?: string[]) {
  return useQuery({
    queryKey: ["creative-library", "search", query, tags],
    queryFn: () => searchCreativeIdeas({ query, tags }),
    enabled: query.trim().length > 0,
  });
}

export function useDeleteCreativeIdea() {
  const queryClient = useQueryClient();
  const { t } = useI18n();
  return useMutation({
    mutationFn: (ideaId: string) => deleteCreativeIdea(ideaId),
    onSuccess: (_result, ideaId) => {
      void queryClient.invalidateQueries({
        queryKey: ["creative-library", "ideas"],
      });
      void queryClient.removeQueries({
        queryKey: ["creative-library", "ideas", ideaId],
      });
    },
    onError: (error: Error) => {
      toast.error(`${t.creativeLibrary.errors.delete}: ${error.message}`);
    },
  });
}
