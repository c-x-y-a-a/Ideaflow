import { DownloadIcon, LoaderIcon, PackageIcon } from "lucide-react";
import { useCallback, useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import {
  Card,
  CardAction,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { urlOfArtifact } from "@/core/artifacts/utils";
import { useAuth } from "@/core/auth/AuthProvider";
import { useI18n } from "@/core/i18n/hooks";
import { installSkill, SkillRequestError } from "@/core/skills/api";
import {
  getFileExtensionDisplayName,
  getFileExtension,
  getFileIcon,
  getFileName,
} from "@/core/utils/files";
import { cn } from "@/lib/utils";

import { useArtifacts } from "./context";

const IMAGE_ARTIFACT_EXTENSIONS = new Set([
  "apng",
  "avif",
  "bmp",
  "gif",
  "jpg",
  "jpeg",
  "png",
  "webp",
]);
const VIDEO_ARTIFACT_EXTENSIONS = new Set(["m4v", "mov", "mp4", "webm"]);

function isImageArtifact(filepath: string) {
  return IMAGE_ARTIFACT_EXTENSIONS.has(getFileExtension(filepath));
}

function isVideoArtifact(filepath: string) {
  return VIDEO_ARTIFACT_EXTENSIONS.has(getFileExtension(filepath));
}

export function ArtifactFileList({
  className,
  files,
  threadId,
}: {
  className?: string;
  files: string[];
  threadId: string;
}) {
  const { t } = useI18n();
  const { user } = useAuth();
  const isAdmin = user?.system_role === "admin";
  const { select: selectArtifact, setOpen } = useArtifacts();
  const [installingFile, setInstallingFile] = useState<string | null>(null);
  const allFilesAreMedia =
    files.length > 0 &&
    files.every((file) => isImageArtifact(file) || isVideoArtifact(file));

  const handleClick = useCallback(
    (filepath: string) => {
      selectArtifact(filepath);
      setOpen(true);
    },
    [selectArtifact, setOpen],
  );

  const handleInstallSkill = useCallback(
    async (e: React.MouseEvent, filepath: string) => {
      e.stopPropagation();
      e.preventDefault();

      if (installingFile) return;

      setInstallingFile(filepath);
      try {
        const result = await installSkill({
          thread_id: threadId,
          path: filepath,
        });
        if (result.success) {
          toast.success(result.message);
        } else {
          toast.error(result.message || "Failed to install skill");
        }
      } catch (error) {
        console.error("Failed to install skill:", error);
        if (error instanceof SkillRequestError && error.isAdminRequired) {
          toast.error(t.settings.skills.installAdminRequired);
        } else {
          toast.error("Failed to install skill");
        }
      } finally {
        setInstallingFile(null);
      }
    },
    [threadId, installingFile, t],
  );

  return (
    <ul
      className={cn(
        allFilesAreMedia
          ? "grid w-full gap-3 sm:grid-cols-2"
          : "flex w-full flex-col gap-4",
        className,
      )}
    >
      {files.map((file) =>
        isImageArtifact(file) || isVideoArtifact(file) ? (
          <Card
            key={file}
            className="relative cursor-pointer gap-0 overflow-hidden p-0"
            onClick={() => handleClick(file)}
          >
            <div className="bg-muted aspect-video w-full overflow-hidden">
              {isVideoArtifact(file) ? (
                <video
                  src={urlOfArtifact({ filepath: file, threadId })}
                  className="size-full object-cover"
                  controls
                  preload="metadata"
                  onClick={(event) => event.stopPropagation()}
                />
              ) : (
                <img
                  src={urlOfArtifact({ filepath: file, threadId })}
                  alt={getFileName(file)}
                  className="size-full object-cover transition-transform duration-200 hover:scale-[1.02]"
                  loading="lazy"
                />
              )}
            </div>
            <CardHeader className="grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1 p-3">
              <CardTitle className="min-w-0 truncate text-sm leading-tight">
                {getFileName(file)}
              </CardTitle>
              <CardDescription className="min-w-0 text-xs">
                {getFileExtensionDisplayName(file)}{" "}
                {isVideoArtifact(file) ? "video" : "image"}
              </CardDescription>
              <CardAction className="row-span-2 self-center">
                <Button variant="ghost" size="sm" asChild>
                  <a
                    href={urlOfArtifact({
                      filepath: file,
                      threadId: threadId,
                      download: true,
                    })}
                    target="_blank"
                    rel="noopener noreferrer"
                    onClick={(e) => e.stopPropagation()}
                  >
                    <DownloadIcon className="size-4" />
                    {t.common.download}
                  </a>
                </Button>
              </CardAction>
            </CardHeader>
          </Card>
        ) : (
          <Card
            key={file}
            className="relative cursor-pointer p-3"
            onClick={() => handleClick(file)}
          >
            <CardHeader className="grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1 pr-2 pl-1">
              <CardTitle className="relative min-w-0 pl-8 leading-tight [overflow-wrap:anywhere] break-words">
                <div className="min-w-0">{getFileName(file)}</div>
                <div className="absolute top-2 -left-0.5">
                  {getFileIcon(file, "size-6")}
                </div>
              </CardTitle>
              <CardDescription className="min-w-0 pl-8 text-xs">
                {getFileExtensionDisplayName(file)} file
              </CardDescription>
              <CardAction className="row-span-1 self-center">
                {file.endsWith(".skill") && isAdmin && (
                  <Button
                    variant="ghost"
                    disabled={installingFile === file}
                    onClick={(e) => handleInstallSkill(e, file)}
                  >
                    {installingFile === file ? (
                      <LoaderIcon className="size-4 animate-spin" />
                    ) : (
                      <PackageIcon className="size-4" />
                    )}
                    {t.common.install}
                  </Button>
                )}
                <Button variant="ghost" asChild>
                  <a
                    href={urlOfArtifact({
                      filepath: file,
                      threadId: threadId,
                      download: true,
                    })}
                    target="_blank"
                    rel="noopener noreferrer"
                    onClick={(e) => e.stopPropagation()}
                  >
                    <DownloadIcon className="size-4" />
                    {t.common.download}
                  </a>
                </Button>
              </CardAction>
            </CardHeader>
          </Card>
        ),
      )}
    </ul>
  );
}
