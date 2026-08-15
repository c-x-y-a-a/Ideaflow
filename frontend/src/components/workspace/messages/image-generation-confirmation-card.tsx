import { ImageIcon, SparklesIcon } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { getBackendBaseURL } from "@/core/config";
import type { ImageGenerationConfirmation } from "@/core/messages/utils";
import { cn } from "@/lib/utils";

function resolvePreviewUrl(previewUrl: string) {
  if (!previewUrl) {
    return "";
  }
  if (/^(https?:|data:|blob:)/i.test(previewUrl)) {
    return previewUrl;
  }
  if (previewUrl.startsWith("/")) {
    return `${getBackendBaseURL()}${previewUrl}`;
  }
  return previewUrl;
}

export function ImageGenerationConfirmationCard({
  confirmation,
}: {
  confirmation: ImageGenerationConfirmation;
}) {
  const hasReferenceAssets = confirmation.reference_assets.length > 0;

  return (
    <Card className="w-full gap-4 rounded-lg border-blue-200/80 bg-blue-50/35 py-4 shadow-none dark:border-blue-900/60 dark:bg-blue-950/20">
      <CardHeader className="grid-cols-[minmax(0,1fr)_auto] gap-3 px-4">
        <CardTitle className="flex min-w-0 items-center gap-2 text-sm leading-tight">
          <SparklesIcon className="size-4 shrink-0 text-blue-500" />
          <span className="truncate">图片生成方案</span>
        </CardTitle>
        <Badge
          variant="outline"
          className="border-blue-200 bg-white/70 text-xs text-blue-700 dark:border-blue-800 dark:bg-blue-950/70 dark:text-blue-200"
        >
          待确认
        </Badge>
      </CardHeader>
      <CardContent className="space-y-4 px-4">
        <div className="text-muted-foreground grid gap-2 text-xs sm:grid-cols-3">
          <div className="bg-background/70 rounded-md border px-3 py-2">
            <div className="text-[11px]">比例</div>
            <div className="text-foreground mt-0.5 font-medium">
              {confirmation.aspect_ratio}
            </div>
          </div>
          <div className="bg-background/70 rounded-md border px-3 py-2">
            <div className="text-[11px]">张数</div>
            <div className="text-foreground mt-0.5 font-medium">
              {confirmation.count}
            </div>
          </div>
          <div className="bg-background/70 rounded-md border px-3 py-2">
            <div className="text-[11px]">风格</div>
            <div className="text-foreground mt-0.5 truncate font-medium">
              {confirmation.style_preset || "默认"}
            </div>
          </div>
        </div>

        <div>
          <div className="text-muted-foreground mb-1 text-xs font-medium">
            Prompt
          </div>
          <p className="bg-background/70 max-h-32 overflow-auto rounded-md border px-3 py-2 text-sm leading-6 whitespace-pre-wrap">
            {confirmation.prompt}
          </p>
        </div>

        {confirmation.negative_prompt && (
          <div>
            <div className="text-muted-foreground mb-1 text-xs font-medium">
              Negative prompt
            </div>
            <p className="bg-background/70 rounded-md border px-3 py-2 text-sm leading-6 whitespace-pre-wrap">
              {confirmation.negative_prompt}
            </p>
          </div>
        )}

        <div>
          <div className="text-muted-foreground mb-2 flex items-center gap-2 text-xs font-medium">
            <ImageIcon className="size-3.5" />
            <span>引用素材</span>
          </div>
          {hasReferenceAssets ? (
            <div className="grid gap-3 sm:grid-cols-2">
              {confirmation.reference_assets.map((asset) => {
                const previewUrl = resolvePreviewUrl(asset.preview_url);
                const isImage = asset.asset_type === "image";
                return (
                  <div
                    key={asset.asset_id}
                    className={cn(
                      "bg-background/80 overflow-hidden rounded-lg border",
                      asset.missing && "border-destructive/40",
                    )}
                  >
                    <div className="bg-muted aspect-video w-full overflow-hidden">
                      {previewUrl && isImage ? (
                        <img
                          src={previewUrl}
                          alt={asset.title}
                          className="size-full object-cover"
                          loading="lazy"
                        />
                      ) : previewUrl ? (
                        <video
                          src={previewUrl}
                          className="size-full object-cover"
                          controls
                          preload="metadata"
                        />
                      ) : (
                        <div className="text-muted-foreground flex size-full items-center justify-center">
                          <ImageIcon className="size-6" />
                        </div>
                      )}
                    </div>
                    <div className="space-y-2 p-3">
                      <div className="flex min-w-0 items-center gap-2">
                        <div className="min-w-0 flex-1 truncate text-sm font-medium">
                          {asset.title}
                        </div>
                        <Badge variant="secondary" className="shrink-0 text-xs">
                          {asset.asset_type || "asset"}
                        </Badge>
                      </div>
                      {asset.description && (
                        <p className="text-muted-foreground line-clamp-3 text-xs leading-5">
                          {asset.description}
                        </p>
                      )}
                      {(asset.category || asset.tags.length > 0) && (
                        <div className="flex flex-wrap gap-1.5">
                          {asset.category && (
                            <Badge variant="outline" className="text-[11px]">
                              {asset.category}
                            </Badge>
                          )}
                          {asset.tags.slice(0, 4).map((tag) => (
                            <Badge
                              key={tag}
                              variant="outline"
                              className="text-[11px]"
                            >
                              {tag}
                            </Badge>
                          ))}
                        </div>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          ) : (
            <div className="bg-background/70 text-muted-foreground rounded-md border px-3 py-2 text-sm">
              未选择资产库素材
            </div>
          )}
        </div>
      </CardContent>
    </Card>
  );
}
