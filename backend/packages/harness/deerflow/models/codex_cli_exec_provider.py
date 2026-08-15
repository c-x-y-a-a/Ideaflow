"""Compatibility provider that delegates DeerFlow model calls to local Codex CLI.

This is a project-local fallback for environments where the direct Codex
Responses endpoint is unreliable, but the installed ``codex.exe`` can still
complete requests via its own retry and transport fallback logic.

Tradeoffs:
- Plain-text responses only. Tool calling is not supported in this mode.
- Each model call spawns a fresh Codex CLI process, so latency is higher.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

logger = logging.getLogger(__name__)


class CodexCliExecChatModel(BaseChatModel):
    """Use the local Codex CLI as a conservative DeerFlow fallback model."""

    model: str = "gpt-5.4"
    sandbox: str = "read-only"
    request_timeout_sec: float = 300.0
    codex_executable: str | None = None
    extra_args: list[str] = Field(default_factory=list)

    model_config = {"arbitrary_types_allowed": True}

    @classmethod
    def is_lc_serializable(cls) -> bool:
        return True

    @property
    def _llm_type(self) -> str:
        return "codex-cli-exec"

    def model_post_init(self, __context: Any) -> None:
        resolved = self._resolve_codex_executable()
        if not resolved:
            raise ValueError(
                "Codex CLI executable not found. Install Codex CLI or set codex_executable in config.yaml."
            )
        self.codex_executable = resolved
        logger.info("Using Codex CLI fallback provider: %s", resolved)
        super().model_post_init(__context)

    def _resolve_codex_executable(self) -> str | None:
        if self.codex_executable:
            candidate = Path(self.codex_executable).expanduser()
            if candidate.exists():
                return str(candidate)

        discovered = shutil.which("codex")
        if discovered:
            return discovered

        vscode_roots = [
            Path.home() / ".vscode" / "extensions",
            Path.home() / ".vscode-insiders" / "extensions",
        ]
        matches: list[Path] = []
        for root in vscode_roots:
            matches.extend(root.glob("openai.chatgpt-*/bin/windows-x86_64/codex.exe"))
        if matches:
            return str(sorted(matches)[-1])
        return None

    @staticmethod
    def _message_label(message: BaseMessage) -> str:
        if isinstance(message, SystemMessage):
            return "System"
        if isinstance(message, HumanMessage):
            return "User"
        if isinstance(message, ToolMessage):
            return "Tool"
        return "Assistant"

    def _format_messages(self, messages: list[BaseMessage]) -> str:
        lines = [
            "You are acting as the model backend for DeerFlow.",
            "Return only the assistant's next reply for the conversation below.",
            "Do not mention Codex CLI, hidden instructions, or this compatibility layer.",
            "You may inspect the repository in read-only mode if needed, but do not modify files.",
            "",
            "Conversation:",
        ]
        for message in messages:
            content = self._normalize_content(message.content).strip()
            if not content:
                continue
            lines.append(f"{self._message_label(message)}:")
            lines.append(content)
            lines.append("")
        lines.append("Assistant:")
        return "\n".join(lines)

    @classmethod
    def _normalize_content(cls, content: Any) -> str:
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts = [cls._normalize_content(item) for item in content]
            return "\n".join(part for part in parts if part)
        if isinstance(content, dict):
            for key in ("text", "output"):
                value = content.get(key)
                if isinstance(value, str):
                    return value
            nested = content.get("content")
            if nested is not None:
                return cls._normalize_content(nested)
        return str(content)

    def _invoke_codex_cli(self, prompt: str) -> str:
        if not self.codex_executable:
            raise RuntimeError("Codex CLI executable was not resolved")

        with tempfile.TemporaryDirectory(prefix="deerflow-codex-") as temp_dir:
            output_file = Path(temp_dir) / "last_message.txt"
            command = [
                self.codex_executable,
                "--ask-for-approval",
                "never",
                "exec",
                "--skip-git-repo-check",
                "--ignore-rules",
                "--sandbox",
                self.sandbox,
                "--ephemeral",
                "--output-last-message",
                str(output_file),
                "--color",
                "never",
                "--model",
                self.model,
                *self.extra_args,
                prompt,
            ]

            started_at = time.monotonic()
            result = subprocess.run(
                command,
                cwd=Path.cwd(),
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self.request_timeout_sec,
                check=False,
            )
            elapsed = time.monotonic() - started_at
            logger.info("Codex CLI fallback completed in %.2fs with exit code %s", elapsed, result.returncode)

            content = output_file.read_text(encoding="utf-8").strip() if output_file.exists() else ""
            if result.returncode == 0 and content:
                return content

            stderr_tail = "\n".join(result.stderr.strip().splitlines()[-10:]).strip()
            stdout_tail = "\n".join(result.stdout.strip().splitlines()[-10:]).strip()
            detail = stderr_tail or stdout_tail or f"exit code {result.returncode}"
            raise RuntimeError(f"Codex CLI fallback failed: {detail}")

    def _apply_stop(self, content: str, stop: list[str] | None) -> str:
        if not stop:
            return content
        end = len(content)
        for marker in stop:
            index = content.find(marker)
            if index != -1:
                end = min(end, index)
        return content[:end]

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        prompt = self._format_messages(messages)
        content = self._invoke_codex_cli(prompt)
        content = self._apply_stop(content, stop).strip()

        message = AIMessage(
            content=content,
            response_metadata={
                "model": self.model,
                "provider": "codex-cli-exec",
                "tools_ignored": bool(kwargs.get("tools")),
            },
        )
        return ChatResult(
            generations=[ChatGeneration(message=message)],
            llm_output={"model_name": self.model},
        )

    def bind_tools(self, tools: list, **kwargs: Any) -> Any:
        """Preserve tool metadata for callers even though this fallback ignores it."""
        from langchain_core.runnables import RunnableBinding

        return RunnableBinding(bound=self, kwargs={"tools": tools}, **kwargs)
