"use client";

import {
  ArrowLeftIcon,
  ImageIcon,
  PlusIcon,
  SearchIcon,
  SparklesIcon,
  Trash2Icon,
  UploadIcon,
  VideoIcon,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Empty,
  EmptyDescription,
  EmptyHeader,
  EmptyMedia,
  EmptyTitle,
} from "@/components/ui/empty";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import {
  WorkspaceBody,
  WorkspaceContainer,
  WorkspaceHeader,
} from "@/components/workspace/workspace-container";
import {
  useAnalyzeAsset,
  useAssets,
  useDeleteAsset,
  useUploadAsset,
} from "@/core/asset-library/hooks";
import type {
  AssetItem,
  AssetListParams,
  AssetType,
} from "@/core/asset-library/types";
import { useI18n } from "@/core/i18n/hooks";

const CATEGORY_PRESETS = ["角色", "场景", "物品", "参考", "其他"];

type AssetModule = {
  type: AssetType;
  title: string;
  description: string;
  uploadTitle: string;
  uploadHint: string;
  emptyDescription: string;
  accept: string;
  category: string;
  icon: typeof ImageIcon;
};

function formatBytes(size: number) {
  if (!Number.isFinite(size) || size <= 0) {
    return "0 B";
  }
  const units = ["B", "KB", "MB", "GB"];
  let value = size;
  let index = 0;
  while (value >= 1024 && index < units.length - 1) {
    value /= 1024;
    index += 1;
  }
  return `${value.toFixed(value >= 10 || index === 0 ? 0 : 1)} ${units[index]}`;
}

function formatTimestamp(value: string, locale: string) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return value;
  }
  return new Intl.DateTimeFormat(locale === "zh-CN" ? "zh-CN" : "en-US", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).format(date);
}

function useDebouncedValue(value: string, delayMs = 300) {
  const [debounced, setDebounced] = useState(value);

  useEffect(() => {
    const timer = window.setTimeout(() => setDebounced(value), delayMs);
    return () => window.clearTimeout(timer);
  }, [delayMs, value]);

  return debounced;
}

function getAssetModules(
  copy: ReturnType<typeof useI18n>["t"]["assetLibrary"],
): AssetModule[] {
  return [
    {
      type: "image",
      title: copy.filters.images,
      description: "集中管理角色照、场景图、参考图和分镜素材。",
      uploadTitle: "上传图片",
      uploadHint: "支持 JPG、PNG、WEBP、GIF 等图片素材。",
      emptyDescription: "上传图片素材，沉淀角色、场景、构图和视觉参考。",
      accept: "image/*",
      category: copy.types.image,
      icon: ImageIcon,
    },
    {
      type: "video",
      title: copy.filters.videos,
      description: "集中管理样片、镜头片段、参考视频和可复用成片。",
      uploadTitle: "上传视频",
      uploadHint: "支持 MP4、MOV、WEBM、M4V 等视频素材。",
      emptyDescription: "上传视频素材，沉淀样片、镜头片段和风格参考。",
      accept: "video/*",
      category: copy.types.video,
      icon: VideoIcon,
    },
  ];
}

function fileMatchesType(file: File, type: AssetType) {
  if (file.type.startsWith(`${type}/`)) {
    return true;
  }
  const extension = file.name.split(".").pop()?.toLowerCase();
  if (type === "image") {
    return ["jpg", "jpeg", "png", "webp", "gif"].includes(extension ?? "");
  }
  return ["mp4", "mov", "webm", "m4v"].includes(extension ?? "");
}

export default function AssetLibraryPage() {
  const { t, locale } = useI18n();
  const copy = t.assetLibrary;
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [selectedType, setSelectedType] = useState<AssetType | null>(null);
  const [query, setQuery] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [isUploadOpen, setIsUploadOpen] = useState(false);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [fileTypeError, setFileTypeError] = useState("");
  const [title, setTitle] = useState("");
  const [category, setCategory] = useState("");
  const [manualDescription, setManualDescription] = useState("");
  const [analyzingId, setAnalyzingId] = useState<string | null>(null);
  const modules = useMemo(() => getAssetModules(copy), [copy]);
  const selectedModule = modules.find((module) => module.type === selectedType);
  const debouncedQuery = useDebouncedValue(query);
  const debouncedCategoryFilter = useDebouncedValue(categoryFilter);
  const overviewAssetsQuery = useAssets({ asset_type: "all" });
  const params = useMemo<AssetListParams>(
    () => ({
      q: debouncedQuery.trim() || undefined,
      asset_type: selectedType ?? "all",
      category: debouncedCategoryFilter.trim() || undefined,
    }),
    [debouncedCategoryFilter, debouncedQuery, selectedType],
  );
  const assetsQuery = useAssets(params);
  const uploadAsset = useUploadAsset();
  const analyzeAsset = useAnalyzeAsset();
  const deleteAsset = useDeleteAsset();
  const assets = assetsQuery.data?.items ?? [];
  const moduleCounts = useMemo(() => {
    const overviewAssets = overviewAssetsQuery.data?.items ?? [];
    return {
      image: overviewAssets.filter((asset) => asset.asset_type === "image")
        .length,
      video: overviewAssets.filter((asset) => asset.asset_type === "video")
        .length,
    };
  }, [overviewAssetsQuery.data?.items]);
  const totalAssets = moduleCounts.image + moduleCounts.video;

  useEffect(() => {
    document.title = `${t.sidebar.assetLibrary} - ${t.pages.appName}`;
  }, [t.pages.appName, t.sidebar.assetLibrary]);

  const resetUploadForm = () => {
    setSelectedFile(null);
    setFileTypeError("");
    setTitle("");
    setManualDescription("");
    if (fileInputRef.current) {
      fileInputRef.current.value = "";
    }
  };

  const openModule = (type: AssetType) => {
    const assetModule = modules.find((item) => item.type === type);
    setSelectedType(type);
    setQuery("");
    setCategoryFilter("");
    setIsUploadOpen(false);
    resetUploadForm();
    setCategory(assetModule?.category ?? "");
  };

  const returnToOverview = () => {
    setSelectedType(null);
    setQuery("");
    setCategoryFilter("");
    setIsUploadOpen(false);
    resetUploadForm();
    setCategory("");
  };

  const showUploadForm = () => {
    if (selectedModule && !category.trim()) {
      setCategory(selectedModule.category);
    }
    setIsUploadOpen(true);
  };

  const submitUpload = () => {
    if (!selectedFile || !selectedModule) {
      return;
    }
    if (!fileMatchesType(selectedFile, selectedModule.type)) {
      setFileTypeError(`请选择${selectedModule.title}文件后再上传。`);
      return;
    }
    uploadAsset.mutate(
      {
        file: selectedFile,
        title: title.trim(),
        category: category.trim() || selectedModule.category,
        tags: "",
        manual_description: manualDescription.trim(),
        notes: "",
      },
      {
        onSuccess: () => {
          resetUploadForm();
          setCategory(selectedModule.category);
          setIsUploadOpen(false);
        },
      },
    );
  };

  return (
    <WorkspaceContainer>
      <WorkspaceHeader />
      <WorkspaceBody>
        <div className="mx-auto flex w-full max-w-(--container-width-lg) flex-col gap-5 p-6">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              {selectedModule ? (
                <Button
                  className="mb-2 -ml-2"
                  variant="ghost"
                  size="sm"
                  onClick={returnToOverview}
                >
                  <ArrowLeftIcon />
                  {copy.title}
                </Button>
              ) : null}
              <h1 className="text-2xl font-semibold">
                {selectedModule ? selectedModule.title : copy.title}
              </h1>
              <div className="text-muted-foreground text-sm">
                {selectedModule ? selectedModule.description : copy.subtitle}
              </div>
            </div>
            <div className="flex items-center gap-2">
              <Badge variant="outline">
                {selectedModule ? assets.length : totalAssets}
              </Badge>
              {selectedModule ? (
                <Button onClick={showUploadForm}>
                  <UploadIcon />
                  {selectedModule.uploadTitle}
                </Button>
              ) : null}
            </div>
          </div>

          {selectedModule ? (
            <>
              {isUploadOpen ? (
                <div className="grid gap-3 rounded-lg border p-4">
                  <div className="flex items-start justify-between gap-3">
                    <div>
                      <div className="flex items-center gap-2 font-medium">
                        <UploadIcon className="size-4" />
                        {selectedModule.uploadTitle}
                      </div>
                      <div className="text-muted-foreground mt-1 text-xs">
                        {selectedModule.uploadHint}
                      </div>
                    </div>
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => {
                        setIsUploadOpen(false);
                        resetUploadForm();
                        setCategory(selectedModule.category);
                      }}
                    >
                      {t.common.cancel}
                    </Button>
                  </div>
                  <div className="grid gap-3 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto]">
                    <Input
                      ref={fileInputRef}
                      type="file"
                      accept={selectedModule.accept}
                      onChange={(event) => {
                        const file = event.target.files?.[0] ?? null;
                        setSelectedFile(file);
                        setFileTypeError("");
                        if (file && !title.trim()) {
                          setTitle(file.name.replace(/\.[^.]+$/, ""));
                        }
                        if (
                          file &&
                          !fileMatchesType(file, selectedModule.type)
                        ) {
                          setFileTypeError(
                            `当前模块只支持${selectedModule.title}文件。`,
                          );
                        }
                      }}
                    />
                    <Input
                      value={title}
                      onChange={(event) => setTitle(event.target.value)}
                      placeholder={copy.upload.titlePlaceholder}
                    />
                    <Button
                      onClick={submitUpload}
                      disabled={
                        !selectedFile ||
                        !!fileTypeError ||
                        uploadAsset.isPending
                      }
                    >
                      <UploadIcon />
                      {uploadAsset.isPending
                        ? t.common.loading
                        : copy.upload.submit}
                    </Button>
                  </div>
                  {fileTypeError ? (
                    <div className="text-destructive text-sm">
                      {fileTypeError}
                    </div>
                  ) : null}
                  <div className="grid gap-3 lg:grid-cols-[240px_minmax(0,1fr)]">
                    <Input
                      value={category}
                      onChange={(event) => setCategory(event.target.value)}
                      placeholder={copy.upload.categoryPlaceholder}
                      list="asset-category-presets"
                    />
                    <datalist id="asset-category-presets">
                      {CATEGORY_PRESETS.map((item) => (
                        <option key={item} value={item} />
                      ))}
                    </datalist>
                    <Textarea
                      className="min-h-9 resize-none py-2"
                      rows={1}
                      value={manualDescription}
                      onChange={(event) =>
                        setManualDescription(event.target.value)
                      }
                      placeholder={
                        copy.upload.descriptionPlaceholder ??
                        "给 agent 使用的素材描述，例如主体、场景、风格、用途"
                      }
                    />
                  </div>
                </div>
              ) : null}

              <div className="grid gap-3 lg:grid-cols-[minmax(0,1fr)_220px]">
                <div className="relative">
                  <SearchIcon className="text-muted-foreground pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2" />
                  <Input
                    className="pl-9"
                    value={query}
                    onChange={(event) => setQuery(event.target.value)}
                    placeholder={copy.filters.searchPlaceholder}
                  />
                </div>
                <Input
                  value={categoryFilter}
                  onChange={(event) => setCategoryFilter(event.target.value)}
                  placeholder={copy.filters.categoryPlaceholder}
                  list="asset-category-presets"
                />
              </div>

              {assetsQuery.isLoading ? (
                <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                  <Skeleton className="aspect-[4/3]" />
                  <Skeleton className="aspect-[4/3]" />
                  <Skeleton className="aspect-[4/3]" />
                </div>
              ) : assets.length > 0 ? (
                <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                  {assets.map((asset) => (
                    <AssetCard
                      key={asset.id}
                      asset={asset}
                      locale={locale}
                      copy={copy}
                      onDelete={() => deleteAsset.mutate(asset.id)}
                      onAnalyze={() => {
                        setAnalyzingId(asset.id);
                        analyzeAsset.mutate(asset.id, {
                          onSettled: () => setAnalyzingId(null),
                        });
                      }}
                      deleting={deleteAsset.isPending}
                      analyzing={analyzingId === asset.id}
                    />
                  ))}
                </div>
              ) : (
                <Empty className="border">
                  <EmptyHeader>
                    <EmptyMedia variant="icon">
                      <selectedModule.icon />
                    </EmptyMedia>
                    <EmptyTitle>{copy.emptyTitle}</EmptyTitle>
                    <EmptyDescription>
                      {selectedModule.emptyDescription}
                    </EmptyDescription>
                  </EmptyHeader>
                  <Button onClick={showUploadForm}>
                    <UploadIcon />
                    {selectedModule.uploadTitle}
                  </Button>
                </Empty>
              )}

              {assetsQuery.error ? (
                <div className="text-destructive text-sm">
                  {copy.errors.load}: {assetsQuery.error.message}
                </div>
              ) : null}
            </>
          ) : (
            <>
              <div className="grid gap-4 md:grid-cols-2">
                {modules.map((assetModule) => (
                  <AssetModuleCard
                    key={assetModule.type}
                    module={assetModule}
                    count={moduleCounts[assetModule.type]}
                    isLoading={overviewAssetsQuery.isLoading}
                    onOpen={() => openModule(assetModule.type)}
                  />
                ))}
              </div>
              {overviewAssetsQuery.error ? (
                <div className="text-destructive text-sm">
                  {copy.errors.load}: {overviewAssetsQuery.error.message}
                </div>
              ) : null}
            </>
          )}
        </div>
      </WorkspaceBody>
    </WorkspaceContainer>
  );
}

function AssetModuleCard({
  module,
  count,
  isLoading,
  onOpen,
}: {
  module: AssetModule;
  count: number;
  isLoading: boolean;
  onOpen: () => void;
}) {
  const Icon = module.icon;

  return (
    <button
      type="button"
      className="hover:bg-muted/50 focus-visible:ring-ring grid min-h-52 rounded-lg border p-5 text-left transition focus-visible:ring-2 focus-visible:outline-none"
      onClick={onOpen}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="bg-muted flex size-11 items-center justify-center rounded-md">
          <Icon className="size-5" />
        </div>
        <Badge variant="outline">{isLoading ? "..." : count}</Badge>
      </div>
      <div className="mt-5">
        <div className="text-lg font-semibold">{module.title}</div>
        <div className="text-muted-foreground mt-2 text-sm">
          {module.description}
        </div>
      </div>
      <div className="text-muted-foreground mt-auto flex items-center gap-2 pt-5 text-sm">
        <PlusIcon className="size-4" />
        {module.uploadTitle}
      </div>
    </button>
  );
}

function AssetCard({
  asset,
  locale,
  copy,
  onDelete,
  onAnalyze,
  deleting,
  analyzing,
}: {
  asset: AssetItem;
  locale: string;
  copy: ReturnType<typeof useI18n>["t"]["assetLibrary"];
  onDelete: () => void;
  onAnalyze: () => void;
  deleting: boolean;
  analyzing: boolean;
}) {
  const description =
    asset.effective_description ||
    asset.manual_description ||
    asset.ai_description ||
    asset.notes;
  const sourceLabel =
    asset.description_source === "ai"
      ? (copy.description?.ai ?? "AI")
      : asset.description_source === "manual"
        ? (copy.description?.manual ?? "人工")
        : null;

  return (
    <div className="overflow-hidden rounded-lg border">
      <div className="bg-muted relative aspect-video">
        {asset.asset_type === "image" ? (
          <img
            src={asset.preview_url}
            alt={asset.title}
            className="size-full object-cover"
            loading="lazy"
            decoding="async"
          />
        ) : (
          <video
            src={asset.preview_url}
            className="size-full object-cover"
            controls
            preload="none"
          />
        )}
        <Badge className="absolute top-2 left-2" variant="secondary">
          {asset.asset_type === "image" ? copy.types.image : copy.types.video}
        </Badge>
      </div>
      <div className="flex flex-col gap-3 p-4">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="truncate font-medium">{asset.title}</div>
            <div className="text-muted-foreground mt-1 truncate text-xs">
              {asset.filename}
            </div>
          </div>
          <Button
            variant="outline"
            size="icon"
            onClick={onDelete}
            disabled={deleting}
            aria-label={copy.actions.delete}
          >
            <Trash2Icon />
          </Button>
        </div>
        <div className="flex flex-wrap gap-2">
          {asset.category ? (
            <Badge variant="outline">{asset.category}</Badge>
          ) : null}
          <Badge variant="outline">{formatBytes(asset.size_bytes)}</Badge>
          {asset.tags.slice(0, 5).map((tag) => (
            <Badge key={tag} variant="secondary">
              {tag}
            </Badge>
          ))}
        </div>
        {description ? (
          <div className="text-muted-foreground line-clamp-2 text-sm">
            {sourceLabel ? (
              <span className="text-foreground mr-1 text-xs font-medium">
                {sourceLabel}
              </span>
            ) : null}
            {description}
          </div>
        ) : null}
        {asset.analysis_status === "pending" ? (
          <div className="text-muted-foreground text-xs">
            {copy.description?.pending ?? "AI 描述生成中"}
          </div>
        ) : null}
        {asset.analysis_status === "failed" ? (
          <div className="text-destructive line-clamp-1 text-xs">
            {copy.description?.failed ?? "AI 描述失败"}
            {asset.analysis_error ? `: ${asset.analysis_error}` : ""}
          </div>
        ) : null}
        <div className="flex items-center justify-between gap-2">
          {asset.asset_type === "image" ? (
            <Button
              variant="outline"
              size="sm"
              onClick={onAnalyze}
              disabled={analyzing}
            >
              <SparklesIcon />
              {analyzing
                ? (copy.actions.analyzing ?? "描述中")
                : (copy.actions.analyze ?? "AI 描述")}
            </Button>
          ) : (
            <span />
          )}
        </div>
        <div className="text-muted-foreground text-xs">
          {formatTimestamp(asset.createdAt, locale)}
        </div>
      </div>
    </div>
  );
}
