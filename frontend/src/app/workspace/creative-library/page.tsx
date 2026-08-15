"use client";

import {
  AlertCircleIcon,
  BookOpenIcon,
  DatabaseIcon,
  PlusIcon,
  Trash2Icon,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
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
  useCreateCreativeLibrary,
  useCreativeLibraries,
  useDeleteCreativeLibrary,
} from "@/core/creative-library/hooks";
import type { CreativeLibrary } from "@/core/creative-library/types";
import { useI18n } from "@/core/i18n/hooks";

function fastgptDatasetId(library: CreativeLibrary) {
  const value = library.external?.dataset_id;
  return typeof value === "string" ? value : "";
}

function isFastgptKnowledgeBase(library: CreativeLibrary) {
  return library.external?.provider === "fastgpt" && Boolean(fastgptDatasetId(library));
}

function externalStatus(library: CreativeLibrary) {
  const status = library.external?.status;
  return typeof status === "string" && status ? status : "synced";
}

export default function CreativeLibraryPage() {
  const { t } = useI18n();
  const librariesQuery = useCreativeLibraries();
  const createLibrary = useCreateCreativeLibrary();
  const deleteLibrary = useDeleteCreativeLibrary();
  const [createOpen, setCreateOpen] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<CreativeLibrary | null>(null);
  const [name, setName] = useState("");
  const [datasetId, setDatasetId] = useState("");
  const [description, setDescription] = useState("");

  const knowledgeBases = useMemo(
    () => (librariesQuery.data?.items ?? []).filter(isFastgptKnowledgeBase),
    [librariesQuery.data?.items],
  );

  useEffect(() => {
    document.title = `${t.sidebar.creativeLibrary} - ${t.pages.appName}`;
  }, [t.pages.appName, t.sidebar.creativeLibrary]);

  const resetCreateForm = () => {
    setName("");
    setDatasetId("");
    setDescription("");
  };

  const submitCreate = () => {
    const trimmedName = name.trim();
    const trimmedDatasetId = datasetId.trim();
    if (!trimmedName || !trimmedDatasetId) {
      return;
    }
    createLibrary.mutate(
      {
        name: trimmedName,
        description: description.trim(),
        knowledge_backend: "fastgpt",
        external_dataset_id: trimmedDatasetId,
        enabled: true,
      },
      {
        onSuccess: () => {
          resetCreateForm();
          setCreateOpen(false);
        },
      },
    );
  };

  const confirmDelete = () => {
    if (!deleteTarget) {
      return;
    }
    deleteLibrary.mutate(deleteTarget.id, {
      onSuccess: () => {
        setDeleteTarget(null);
      },
    });
  };

  return (
    <WorkspaceContainer>
      <WorkspaceHeader />
      <WorkspaceBody>
        <div className="mx-auto flex w-full max-w-(--container-width-lg) flex-col gap-5 p-6">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <h1 className="text-2xl font-semibold">知识库</h1>
              <p className="text-muted-foreground mt-1 text-sm">
                连接 FastGPT 知识库，让 Agent 知道有哪些库、每个库适合检索什么内容。
              </p>
            </div>
            <Button onClick={() => setCreateOpen(true)}>
              <PlusIcon />
              连接知识库
            </Button>
          </div>

          <div className="text-muted-foreground rounded-lg border p-4 text-sm">
            这里保存的是 DeerFlow 到 FastGPT dataset 的连接映射。删除连接不会删除 FastGPT
            后台里的真实知识库。Agent 运行时会读取这些连接，并在调用
            <span className="text-foreground mx-1 font-mono">
              search_fastgpt_knowledge
            </span>
            时自动选择合适的 dataset_id。
          </div>

          {librariesQuery.error ? (
            <div className="text-destructive flex items-center gap-2 text-sm">
              <AlertCircleIcon className="size-4" />
              加载知识库失败: {librariesQuery.error.message}
            </div>
          ) : null}

          {librariesQuery.isLoading ? (
            <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
              <Skeleton className="h-48" />
              <Skeleton className="h-48" />
              <Skeleton className="h-48" />
            </div>
          ) : knowledgeBases.length > 0 ? (
            <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
              {knowledgeBases.map((library) => {
                const status = externalStatus(library);
                return (
                  <div
                    key={library.id}
                    className="flex min-h-48 flex-col justify-between rounded-lg border p-5"
                    data-testid={`knowledge-base-card-${library.id}`}
                  >
                    <div className="flex items-start justify-between gap-3">
                      <div className="bg-muted text-muted-foreground flex size-10 items-center justify-center rounded-md">
                        <DatabaseIcon className="size-5" />
                      </div>
                      <Badge
                        variant={status === "failed" ? "destructive" : "outline"}
                      >
                        {status === "failed" ? "连接异常" : "FastGPT"}
                      </Badge>
                    </div>

                    <div className="mt-5 min-w-0">
                      <div className="truncate text-lg font-semibold">
                        {library.name}
                      </div>
                      <div className="text-muted-foreground mt-2 line-clamp-3 text-sm">
                        {library.description || "暂无描述"}
                      </div>
                    </div>

                    <div className="mt-5 flex items-end justify-between gap-3">
                      <div className="min-w-0">
                        <div className="text-muted-foreground text-xs">
                          Dataset ID
                        </div>
                        <div className="truncate font-mono text-xs">
                          {fastgptDatasetId(library)}
                        </div>
                      </div>
                      <Button
                        variant="outline"
                        size="icon-sm"
                        onClick={() => setDeleteTarget(library)}
                        aria-label="删除知识库连接"
                      >
                        <Trash2Icon />
                      </Button>
                    </div>
                  </div>
                );
              })}
            </div>
          ) : (
            <Empty className="border">
              <EmptyHeader>
                <EmptyMedia variant="icon">
                  <BookOpenIcon />
                </EmptyMedia>
                <EmptyTitle>还没有连接知识库</EmptyTitle>
                <EmptyDescription>
                  在 FastGPT 创建知识库后，把名称、dataset_id 和简短描述填到这里。
                </EmptyDescription>
              </EmptyHeader>
            </Empty>
          )}
        </div>
      </WorkspaceBody>

      <Dialog open={createOpen} onOpenChange={setCreateOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>连接知识库</DialogTitle>
            <DialogDescription>
              这里不会创建 FastGPT 真实知识库，只保存一个可供 Agent 使用的连接映射。
            </DialogDescription>
          </DialogHeader>
          <div className="grid gap-3">
            <Input
              value={name}
              onChange={(event) => setName(event.target.value)}
              maxLength={80}
              placeholder="知识库名称，例如：萌宠爆款案例库"
            />
            <Input
              value={datasetId}
              onChange={(event) => setDatasetId(event.target.value)}
              maxLength={200}
              placeholder="FastGPT dataset_id"
            />
            <Textarea
              value={description}
              onChange={(event) => setDescription(event.target.value)}
              maxLength={500}
              placeholder="简短描述这个知识库适合检索什么内容"
            />
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setCreateOpen(false)}>
              取消
            </Button>
            <Button
              onClick={submitCreate}
              disabled={!name.trim() || !datasetId.trim() || createLibrary.isPending}
            >
              {createLibrary.isPending ? "连接中" : "确认连接"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog
        open={Boolean(deleteTarget)}
        onOpenChange={(open) => {
          if (!open) {
            setDeleteTarget(null);
          }
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>删除知识库连接</DialogTitle>
            <DialogDescription>
              只会从 DeerFlow 移除这个连接，不会删除 FastGPT 里的真实知识库。
            </DialogDescription>
          </DialogHeader>
          <div className="rounded-md border p-3 text-sm">
            {deleteTarget?.name}
            <div className="text-muted-foreground mt-1 font-mono text-xs">
              {deleteTarget ? fastgptDatasetId(deleteTarget) : ""}
            </div>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setDeleteTarget(null)}>
              取消
            </Button>
            <Button
              variant="destructive"
              onClick={confirmDelete}
              disabled={deleteLibrary.isPending}
            >
              {deleteLibrary.isPending ? "删除中" : "确认删除"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </WorkspaceContainer>
  );
}
