from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated

from langchain.tools import InjectedToolCallId, tool
from langchain_core.messages import ToolMessage
from langgraph.types import Command

from deerflow.config.paths import VIRTUAL_PATH_PREFIX, get_paths
from deerflow.runtime.user_context import resolve_runtime_user_id
from deerflow.tools.builtins.generate_video_tool import (
    VideoGenerationConfigError,
    _get_outputs_path,
    _get_thread_id,
)
from deerflow.tools.types import Runtime

_VIDEO_OUTPUT_DIR = "generated-videos"
_SUPPORTED_EXTENSIONS = {".mp4", ".mov", ".m4v", ".webm"}
_SAFE_OUTPUT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*\.mp4$")


def _resolve_thread_video_path(runtime: Runtime, video_path: str) -> Path:
    value = (video_path or "").strip()
    if not value:
        raise VideoGenerationConfigError("Video path cannot be empty.")

    thread_id = _get_thread_id(runtime)
    if not thread_id:
        raise VideoGenerationConfigError("Thread ID is not available.")

    user_id = resolve_runtime_user_id(runtime)
    thread_data = (runtime.state or {}).get("thread_data") or {}
    allowed_dirs = [
        Path(path).resolve()
        for path in (
            thread_data.get("uploads_path"),
            thread_data.get("workspace_path"),
            thread_data.get("outputs_path"),
        )
        if path
    ]
    if not allowed_dirs:
        raise VideoGenerationConfigError("Thread file directories are not available.")

    stripped = value.lstrip("/")
    virtual_prefix = VIRTUAL_PATH_PREFIX.lstrip("/")
    if stripped == virtual_prefix or stripped.startswith(virtual_prefix + "/"):
        actual_path = get_paths().resolve_virtual_path(thread_id, value, user_id=user_id)
    else:
        actual_path = Path(value).expanduser().resolve()

    resolved = actual_path.resolve()
    for allowed_dir in allowed_dirs:
        try:
            resolved.relative_to(allowed_dir)
            break
        except ValueError:
            continue
    else:
        raise VideoGenerationConfigError(
            "Storyboard videos must be files under /mnt/user-data/uploads, /mnt/user-data/workspace, or /mnt/user-data/outputs."
        )

    if not resolved.is_file():
        raise VideoGenerationConfigError(f"Storyboard video file not found: {video_path}")
    if resolved.suffix.lower() not in _SUPPORTED_EXTENSIONS:
        raise VideoGenerationConfigError(
            f"Unsupported storyboard video format: {resolved.suffix or '(none)'}. Use MP4, MOV, M4V, or WebM."
        )
    return resolved


def _resolve_output_path(runtime: Runtime, output_filename: str | None) -> tuple[Path, str]:
    outputs_path = _get_outputs_path(runtime)
    target_dir = outputs_path / _VIDEO_OUTPUT_DIR
    target_dir.mkdir(parents=True, exist_ok=True)

    if output_filename and output_filename.strip():
        filename = output_filename.strip()
        if not filename.lower().endswith(".mp4"):
            filename = f"{filename}.mp4"
        if not _SAFE_OUTPUT_RE.match(filename):
            raise VideoGenerationConfigError(
                "output_filename must contain only letters, numbers, dots, underscores, or hyphens, and end with .mp4."
            )
    else:
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        filename = f"storyboard-merged-{timestamp}-{uuid.uuid4().hex[:8]}.mp4"

    target = (target_dir / filename).resolve()
    try:
        target.relative_to(outputs_path)
    except ValueError as exc:
        raise VideoGenerationConfigError("Merged video path escaped the outputs directory.") from exc
    return target, f"{VIRTUAL_PATH_PREFIX}/outputs/{_VIDEO_OUTPUT_DIR}/{filename}"


def _resolve_size(target_width: int | None, target_height: int | None) -> tuple[int, int]:
    width = int(target_width or 1280)
    height = int(target_height or 720)
    if width < 320 or height < 320 or width > 3840 or height > 3840:
        raise VideoGenerationConfigError("target_width and target_height must be between 320 and 3840.")
    if width % 2:
        width += 1
    if height % 2:
        height += 1
    return width, height


def _resolve_fps(fps: int | None) -> int:
    value = int(fps or 30)
    if value < 1 or value > 60:
        raise VideoGenerationConfigError("fps must be between 1 and 60.")
    return value


def _video_filter(width: int, height: int, fps: int, fit: str | None) -> str:
    mode = (fit or "contain").strip().lower()
    if mode == "cover":
        return (
            f"scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height},setsar=1,fps={fps},format=yuv420p"
        )
    if mode != "contain":
        raise VideoGenerationConfigError("fit must be 'contain' or 'cover'.")
    return (
        f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps},format=yuv420p"
    )


def _run_command(args: list[str], *, timeout_seconds: int) -> None:
    try:
        result = subprocess.run(
            args,
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
        )
    except FileNotFoundError as exc:
        raise VideoGenerationConfigError("ffmpeg is not installed or not available on PATH.") from exc
    except subprocess.TimeoutExpired as exc:
        raise VideoGenerationConfigError("ffmpeg timed out while merging storyboard videos.") from exc

    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()[-1200:]
        raise VideoGenerationConfigError(f"ffmpeg failed while merging storyboard videos: {detail}")


def _has_audio_stream(*, ffprobe_path: str, source: Path) -> bool:
    try:
        result = subprocess.run(
            [
                ffprobe_path,
                "-v",
                "error",
                "-select_streams",
                "a:0",
                "-show_entries",
                "stream=index",
                "-of",
                "csv=p=0",
                str(source),
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0 and bool(result.stdout.strip())


def _normalize_clip(
    *,
    ffmpeg_path: str,
    ffprobe_path: str | None,
    source: Path,
    target: Path,
    width: int,
    height: int,
    fps: int,
    fit: str | None,
    preserve_audio: bool,
) -> None:
    args = [
        ffmpeg_path,
        "-y",
        "-i",
        str(source),
    ]
    has_audio = bool(
        preserve_audio
        and ffprobe_path
        and _has_audio_stream(ffprobe_path=ffprobe_path, source=source)
    )
    if preserve_audio and not has_audio:
        args.extend(
            [
                "-f",
                "lavfi",
                "-i",
                "anullsrc=channel_layout=stereo:sample_rate=48000",
            ]
        )

    args.extend(
        [
            "-vf",
            _video_filter(width, height, fps, fit),
            "-map",
            "0:v:0",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "18",
        ]
    )
    if preserve_audio:
        args.extend(["-map", "0:a:0" if has_audio else "1:a:0"])
        args.extend(["-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-shortest"])
    else:
        args.extend(["-an"])
    args.extend(["-movflags", "+faststart", str(target)])

    _run_command(
        args,
        timeout_seconds=600,
    )


def _concat_clips(*, ffmpeg_path: str, normalized_clips: list[Path], output_path: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="deerflow-storyboard-concat-") as temp_dir:
        list_file = Path(temp_dir) / "concat.txt"
        lines = [f"file '{clip.as_posix()}'" for clip in normalized_clips]
        list_file.write_text("\n".join(lines), encoding="utf-8")
        _run_command(
            [
                ffmpeg_path,
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(list_file),
                "-c",
                "copy",
                "-movflags",
                "+faststart",
                str(output_path),
            ],
            timeout_seconds=600,
        )


@tool("merge_storyboard_videos", parse_docstring=True)
def merge_storyboard_videos_tool(
    runtime: Runtime,
    video_paths: list[str],
    tool_call_id: Annotated[str, InjectedToolCallId],
    output_filename: str | None = None,
    target_width: int | None = 1280,
    target_height: int | None = 720,
    fps: int | None = 30,
    fit: str | None = "contain",
    preserve_audio: bool = True,
) -> Command:
    """Merge storyboard video clips into one MP4 in the exact provided order.

    Use this tool after multiple storyboard/shot clips have already been
    generated and the user asks to combine them into a complete video, final
    cut, rough cut, or merged storyboard video. The order of `video_paths` is
    the final timeline order, so preserve the storyboard order carefully.

    This tool uses local ffmpeg. It normalizes every clip to the same size,
    frame rate, H.264 video codec, and AAC audio codec, then concatenates them.
    It does not generate new visual content and does not call an external video
    model.

    Args:
        video_paths: Ordered list of local `/mnt/user-data/...` video paths to merge. Use at least two clips.
        output_filename: Optional output MP4 filename. Defaults to a timestamped storyboard-merged file.
        target_width: Output width in pixels, default 1280.
        target_height: Output height in pixels, default 720.
        fps: Output frame rate, default 30.
        fit: "contain" preserves full frames with padding; "cover" crops to fill.
        preserve_audio: Whether to keep original clip audio. Defaults to true. Clips without audio get a silent track for stable merging.
    """
    try:
        if len(video_paths) < 2:
            raise VideoGenerationConfigError("At least two storyboard video clips are required to merge.")
        if len(video_paths) > 50:
            raise VideoGenerationConfigError("At most 50 storyboard video clips can be merged at once.")

        ffmpeg_path = shutil.which("ffmpeg")
        if not ffmpeg_path:
            raise VideoGenerationConfigError("ffmpeg is not installed or not available on PATH.")
        ffprobe_path = shutil.which("ffprobe")

        sources = [_resolve_thread_video_path(runtime, path) for path in video_paths]
        output_path, virtual_output_path = _resolve_output_path(runtime, output_filename)
        width, height = _resolve_size(target_width, target_height)
        resolved_fps = _resolve_fps(fps)

        with tempfile.TemporaryDirectory(prefix="deerflow-storyboard-merge-") as temp_dir:
            normalized_clips: list[Path] = []
            for index, source in enumerate(sources):
                normalized = Path(temp_dir) / f"clip-{index:04d}.mp4"
                _normalize_clip(
                    ffmpeg_path=ffmpeg_path,
                    ffprobe_path=ffprobe_path,
                    source=source,
                    target=normalized,
                    width=width,
                    height=height,
                    fps=resolved_fps,
                    fit=fit,
                    preserve_audio=preserve_audio,
                )
                normalized_clips.append(normalized)
            _concat_clips(ffmpeg_path=ffmpeg_path, normalized_clips=normalized_clips, output_path=output_path)

        payload = {
            "generated_videos": [virtual_output_path],
            "merged_video": {
                "path": virtual_output_path,
                "source_count": len(sources),
                "target_width": width,
                "target_height": height,
                "fps": resolved_fps,
                "fit": (fit or "contain").strip().lower(),
                "preserve_audio": bool(preserve_audio),
            },
        }
        return Command(
            update={
                "messages": [
                    ToolMessage(
                        json.dumps(payload, ensure_ascii=False),
                        tool_call_id=tool_call_id,
                        name="merge_storyboard_videos",
                        additional_kwargs=payload,
                    )
                ],
            },
        )
    except Exception as exc:
        return Command(
            update={
                "messages": [
                    ToolMessage(
                        f"Error: {type(exc).__name__}: {exc}",
                        tool_call_id=tool_call_id,
                        name="merge_storyboard_videos",
                    )
                ]
            },
        )
