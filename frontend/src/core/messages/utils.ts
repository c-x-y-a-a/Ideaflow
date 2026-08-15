import type { AIMessage, Message } from "@langchain/langgraph-sdk";

import type { MediaJob } from "@/core/media-jobs/api";

interface GenericMessageGroup<T = string> {
  type: T;
  id: string | undefined;
  messages: Message[];
}

interface HumanMessageGroup extends GenericMessageGroup<"human"> {}

interface AssistantProcessingGroup extends GenericMessageGroup<"assistant:processing"> {}

interface AssistantMessageGroup extends GenericMessageGroup<"assistant"> {}

interface AssistantPresentFilesGroup extends GenericMessageGroup<"assistant:present-files"> {}

interface AssistantGeneratedImagesGroup extends GenericMessageGroup<"assistant:generated-images"> {}

interface AssistantImageGenerationConfirmationGroup extends GenericMessageGroup<"assistant:image-generation-confirmation"> {}

interface AssistantGeneratedVideosGroup extends GenericMessageGroup<"assistant:generated-videos"> {}

interface AssistantClarificationGroup extends GenericMessageGroup<"assistant:clarification"> {}

interface AssistantSubagentGroup extends GenericMessageGroup<"assistant:subagent"> {}

export type MessageGroup =
  | HumanMessageGroup
  | AssistantProcessingGroup
  | AssistantMessageGroup
  | AssistantPresentFilesGroup
  | AssistantGeneratedImagesGroup
  | AssistantImageGenerationConfirmationGroup
  | AssistantGeneratedVideosGroup
  | AssistantClarificationGroup
  | AssistantSubagentGroup;

const HIDDEN_CONTROL_MESSAGE_NAMES = new Set([
  "summary",
  "loop_warning",
  "todo_reminder",
  "todo_completion_reminder",
]);
const USER_INPUT_BEGIN = "--- BEGIN USER INPUT ---";
const USER_INPUT_END = "--- END USER INPUT ---";

export function getMessageGroups(messages: Message[]): MessageGroup[] {
  if (messages.length === 0) {
    return [];
  }

  const groups: MessageGroup[] = [];

  // Returns the last group if it can still accept tool messages
  // (i.e. it's an in-flight processing group, not a terminal human/assistant group).
  function lastOpenGroup() {
    const last = groups[groups.length - 1];
    if (
      last &&
      last.type !== "human" &&
      last.type !== "assistant" &&
      last.type !== "assistant:clarification"
    ) {
      return last;
    }
    return null;
  }

  for (const message of messages) {
    if (isHiddenFromUIMessage(message)) {
      continue;
    }

    if (message.type === "human") {
      groups.push({ id: message.id, type: "human", messages: [message] });
      continue;
    }

    if (message.type === "tool") {
      if (isClarificationToolMessage(message)) {
        // Add to the preceding processing group to preserve tool-call association,
        // then also open a standalone clarification group for prominent display.
        lastOpenGroup()?.messages.push(message);
        groups.push({
          id: message.id,
          type: "assistant:clarification",
          messages: [message],
        });
      } else {
        const open = lastOpenGroup();
        if (open) {
          open.messages.push(message);
        } else {
          // Fallback for orphan tool messages — LangGraph `messages-tuple` can
          // emit tool-result events out of order or replay them from subagent
          // state (e.g. bash subagent under LocalSandboxProvider with
          // allow_host_bash). When that happens, the tool message arrives after
          // a terminal group and lastOpenGroup() returns null. Previously we
          // dropped the message with console.error, silently hiding the tool
          // result from the UI. Attach to the most recent group instead so the
          // user can still see what the agent did.
          const lastGroup = groups[groups.length - 1];
          if (lastGroup) {
            lastGroup.messages.push(message);
          } else {
            // groups is empty (shouldn't happen — the outer for loop is guarded
            // by `messages.length === 0 -> return []`), but keep the diagnostic
            // just in case.
            console.error(
              "Unexpected tool message with no preceding group",
              message,
            );
          }
        }
      }
      continue;
    }

    if (message.type === "ai") {
      // A message with answer content and no tool calls becomes its own
      // assistant bubble below, which already renders the message's
      // reasoning_content inside the bubble's <Reasoning> collapsible. Such a
      // message must NOT also feed the processing group, or the ChainOfThought
      // panel above the bubble paints the identical reasoning a second time
      // (#3868). Intermediate reasoning (no content) and tool-calling steps
      // still belong in the processing group.
      const becomesAssistantBubble =
        hasContent(message) && !hasToolCalls(message);

      if (hasPresentFiles(message)) {
        groups.push({
          id: message.id,
          type: "assistant:present-files",
          messages: [message],
        });
      } else if (hasImageGenerationConfirmation(message)) {
        groups.push({
          id: message.id,
          type: "assistant:image-generation-confirmation",
          messages: [message],
        });
      } else if (hasGeneratedImages(message)) {
        groups.push({
          id: message.id,
          type: "assistant:generated-images",
          messages: [message],
        });
      } else if (hasGeneratedVideos(message)) {
        groups.push({
          id: message.id,
          type: "assistant:generated-videos",
          messages: [message],
        });
      } else if (hasSubagent(message)) {
        groups.push({
          id: message.id,
          type: "assistant:subagent",
          messages: [message],
        });
      } else if (
        !becomesAssistantBubble &&
        (hasReasoning(message) || hasToolCalls(message))
      ) {
        const lastGroup = groups[groups.length - 1];
        // Accumulate consecutive intermediate AI messages into one processing group.
        if (lastGroup?.type !== "assistant:processing") {
          groups.push({
            id: message.id,
            type: "assistant:processing",
            messages: [message],
          });
        } else {
          lastGroup.messages.push(message);
        }
      }

      if (becomesAssistantBubble) {
        groups.push({ id: message.id, type: "assistant", messages: [message] });
      }
    }
  }

  return groups;
}

export function groupMessages<T>(
  messages: Message[],
  mapper: (group: MessageGroup) => T,
): T[] {
  return getMessageGroups(messages)
    .map(mapper)
    .filter((result) => result !== undefined && result !== null) as T[];
}

export function getAssistantTurnUsageMessages(groups: MessageGroup[]) {
  const usageMessagesByGroupIndex: Array<Message[] | null> = Array.from(
    { length: groups.length },
    () => null,
  );

  let turnStartIndex: number | null = null;

  for (const [index, group] of groups.entries()) {
    if (group.type === "human") {
      turnStartIndex = null;
      continue;
    }

    turnStartIndex ??= index;

    const nextGroup = groups[index + 1];
    const isTurnEnd = !nextGroup || nextGroup.type === "human";

    if (!isTurnEnd) {
      continue;
    }

    usageMessagesByGroupIndex[index] = groups
      .slice(turnStartIndex, index + 1)
      .flatMap((currentGroup) => currentGroup.messages)
      .filter((message) => message.type === "ai");

    turnStartIndex = null;
  }

  return usageMessagesByGroupIndex;
}

type MessageMetadataLookup = (
  message: Message,
  index: number,
) => { streamMetadata?: Record<string, unknown> } | undefined;

export type StreamingMessageLookup = {
  ids: ReadonlySet<string>;
  messages: ReadonlySet<Message>;
};

export function getStreamingMessageLookup(
  messages: Message[],
  isStreaming: boolean,
  getMessagesMetadata?: MessageMetadataLookup,
): StreamingMessageLookup {
  const streamingMessageIds = new Set<string>();
  const streamingMessages = new Set<Message>();

  if (!isStreaming) {
    return {
      ids: streamingMessageIds,
      messages: streamingMessages,
    };
  }

  messages.forEach((message, index) => {
    if (!getMessagesMetadata?.(message, index)?.streamMetadata) {
      return;
    }

    if (typeof message.id === "string" && message.id.length > 0) {
      streamingMessageIds.add(message.id);
    }
    streamingMessages.add(message);
  });

  return {
    ids: streamingMessageIds,
    messages: streamingMessages,
  };
}

export function isAssistantMessageGroupStreaming(
  groupMessages: Message[],
  streamingMessages: StreamingMessageLookup,
) {
  return groupMessages.some((message) => {
    if (message.type !== "ai") {
      return false;
    }

    return (
      (typeof message.id === "string" &&
        message.id.length > 0 &&
        streamingMessages.ids.has(message.id)) ||
      streamingMessages.messages.has(message)
    );
  });
}

export function getAssistantTurnCopyData(
  messages: Message[],
  { isStreaming = false }: { isStreaming?: boolean } = {},
) {
  if (isStreaming) {
    return null;
  }

  return (
    [...messages]
      .reverse()
      .filter((message) => message.type === "ai")
      .map((message) => {
        const content = extractContentFromMessage(message);
        return content ?? extractReasoningContentFromMessage(message) ?? "";
      })
      .find((content) => content.length > 0) ?? null
  );
}

export function getMessageCopyData(message: Message) {
  const content = extractContentFromMessage(message);
  if (message.type === "human") {
    return stripUploadedFilesTag(content);
  }
  if (content.length > 0) {
    return content;
  }
  return extractReasoningContentFromMessage(message) ?? "";
}

export function extractTextFromMessage(message: Message) {
  if (typeof message.content === "string") {
    const text =
      splitInlineReasoningFromAIMessage(message)?.content ??
      message.content.trim();
    return stripUserInputBoundaryForDisplay(message, text);
  }
  if (Array.isArray(message.content)) {
    const text = message.content
      .map((content) =>
        typeof content === "string"
          ? content
          : content.type === "text"
            ? content.text
            : "",
      )
      .join("\n")
      .trim();
    return stripUserInputBoundaryForDisplay(message, text);
  }
  return "";
}

const THINK_OPEN_TAG = "<think>";
const THINK_TAG_RE = /<think>\s*([\s\S]*?)\s*<\/think>/g;

function splitInlineReasoning(content: string) {
  const reasoningParts: string[] = [];

  // First pass: strip every fully closed `<think>...</think>` pair and
  // collect its body as reasoning.
  let cleaned = content.replace(THINK_TAG_RE, (_, reasoning: string) => {
    const normalized = reasoning.trim();
    if (normalized) {
      reasoningParts.push(normalized);
    }
    return "";
  });

  // Streaming-safe pass: a `<think>` opener whose `</think>` has not arrived
  // yet means the rest of the chunk is reasoning in flight. Route it into the
  // reasoning slot instead of letting it render as message content (the
  // raw-HTML markdown pipeline would otherwise paint the inner text on
  // screen until the closing tag lands).
  //
  // Skip when the opener sits right after a backtick — that is the model
  // talking about `<think>` literally inside markdown inline code, not
  // actually streaming reasoning.
  const openTagIndex = cleaned.indexOf(THINK_OPEN_TAG);
  if (openTagIndex !== -1 && cleaned[openTagIndex - 1] !== "`") {
    const tail = cleaned.slice(openTagIndex + THINK_OPEN_TAG.length).trim();
    if (tail) {
      reasoningParts.push(tail);
    }
    cleaned = cleaned.slice(0, openTagIndex);
  }

  return {
    content: cleaned.trim(),
    reasoning: reasoningParts.length > 0 ? reasoningParts.join("\n\n") : null,
  };
}

function splitInlineReasoningFromAIMessage(message: Message) {
  if (message.type !== "ai" || typeof message.content !== "string") {
    return null;
  }
  return splitInlineReasoning(message.content);
}

export function extractContentFromMessage(message: Message) {
  if (typeof message.content === "string") {
    const text =
      splitInlineReasoningFromAIMessage(message)?.content ??
      message.content.trim();
    return stripUserInputBoundaryForDisplay(message, text);
  }
  if (Array.isArray(message.content)) {
    const text = message.content
      .map((content) => {
        if (typeof content === "string") {
          return content;
        }
        switch (content.type) {
          case "text":
            return content.text;
          case "image_url":
            const imageURL = extractURLFromImageURLContent(content.image_url);
            return `![image](${imageURL})`;
          default:
            return "";
        }
      })
      .join("\n")
      .trim();
    return stripUserInputBoundaryForDisplay(message, text);
  }
  return "";
}

function stripUserInputBoundaryForDisplay(message: Message, text: string) {
  if (message.type !== "human") {
    return text;
  }
  const trimmed = text.trim();
  if (
    !trimmed.startsWith(USER_INPUT_BEGIN) ||
    !trimmed.endsWith(USER_INPUT_END)
  ) {
    return text;
  }
  return trimmed
    .slice(USER_INPUT_BEGIN.length, trimmed.length - USER_INPUT_END.length)
    .trim();
}

export function extractReasoningContentFromMessage(message: Message) {
  if (message.type !== "ai") {
    return null;
  }
  if (
    message.additional_kwargs &&
    "reasoning_content" in message.additional_kwargs
  ) {
    return message.additional_kwargs.reasoning_content as string | null;
  }
  if (Array.isArray(message.content)) {
    const part = message.content[0];
    if (part && typeof part === "object" && "thinking" in part) {
      return part.thinking as string;
    }
  }
  if (typeof message.content === "string") {
    return splitInlineReasoning(message.content).reasoning;
  }
  return null;
}

export function removeReasoningContentFromMessage(message: Message) {
  if (message.type !== "ai" || !message.additional_kwargs) {
    return;
  }
  delete message.additional_kwargs.reasoning_content;
}

export function extractURLFromImageURLContent(
  content:
    | string
    | {
        url: string;
      },
) {
  if (typeof content === "string") {
    return content;
  }
  return content.url;
}

export function hasContent(message: Message) {
  if (typeof message.content === "string") {
    return (
      (
        splitInlineReasoningFromAIMessage(message)?.content ??
        message.content.trim()
      ).length > 0
    );
  }
  if (Array.isArray(message.content)) {
    return message.content.length > 0;
  }
  return false;
}

export function hasReasoning(message: Message) {
  if (message.type !== "ai") {
    return false;
  }
  if (typeof message.additional_kwargs?.reasoning_content === "string") {
    return true;
  }
  if (Array.isArray(message.content)) {
    const part = message.content[0];
    // Compatible with the Anthropic gateway
    return (part as unknown as { type: "thinking" })?.type === "thinking";
  }
  if (typeof message.content === "string") {
    return splitInlineReasoning(message.content).reasoning !== null;
  }
  return false;
}

export function hasToolCalls(message: Message) {
  return (
    message.type === "ai" && message.tool_calls && message.tool_calls.length > 0
  );
}

export function hasPresentFiles(message: Message) {
  return (
    message.type === "ai" &&
    message.tool_calls?.some((toolCall) => toolCall.name === "present_files")
  );
}

export function hasGeneratedImages(message: Message) {
  return (
    message.type === "ai" &&
    message.tool_calls?.some(
      (toolCall) =>
        toolCall.name === "generate_image" ||
        toolCall.name === "generate_image_from_assets",
    )
  );
}

export function hasImageGenerationConfirmation(message: Message) {
  return (
    message.type === "ai" &&
    message.tool_calls?.some(
      (toolCall) => toolCall.name === "prepare_image_generation",
    )
  );
}

export function hasGeneratedVideos(message: Message) {
  return (
    message.type === "ai" &&
    message.tool_calls?.some(
      (toolCall) =>
        toolCall.name === "generate_video" ||
        toolCall.name === "edit_video" ||
        toolCall.name === "generate_video_from_first_frame" ||
        toolCall.name === "generate_video_from_reference_image" ||
        toolCall.name === "merge_storyboard_videos",
    )
  );
}

export function isClarificationToolMessage(message: Message) {
  return message.type === "tool" && message.name === "ask_clarification";
}

export function extractPresentFilesFromMessage(message: Message) {
  if (message.type !== "ai" || !hasPresentFiles(message)) {
    return [];
  }
  const files: string[] = [];
  for (const toolCall of message.tool_calls ?? []) {
    if (
      toolCall.name === "present_files" &&
      Array.isArray(toolCall.args.filepaths)
    ) {
      files.push(...(toolCall.args.filepaths as string[]));
    }
  }
  return files;
}

export function extractGeneratedImagesFromMessages(messages: Message[]) {
  const generateImageToolCallIds = new Set(
    messages
      .filter((message) => message.type === "ai")
      .flatMap((message) => message.tool_calls ?? [])
      .filter(
        (toolCall) =>
          (toolCall.name === "generate_image" ||
            toolCall.name === "generate_image_from_assets") &&
          toolCall.id,
      )
      .map((toolCall) => toolCall.id!),
  );

  if (generateImageToolCallIds.size === 0) {
    return [];
  }

  const files: string[] = [];
  for (const message of messages) {
    if (
      message.type !== "tool" ||
      !message.tool_call_id ||
      !generateImageToolCallIds.has(message.tool_call_id)
    ) {
      continue;
    }

    const additionalImages = readGeneratedImagesPayload(
      message.additional_kwargs,
    );
    files.push(...additionalImages);

    const contentImages = readGeneratedImagesPayload(
      safeJsonParse(extractTextFromMessage(message)),
    );
    files.push(...contentImages);
  }

  return [...new Set(files)];
}

export function extractGeneratedVideosFromMessages(messages: Message[]) {
  return extractGeneratedMediaFromMessages(
    messages,
    [
      "generate_video",
      "edit_video",
      "generate_video_from_first_frame",
      "generate_video_from_reference_image",
      "merge_storyboard_videos",
    ],
    "generated_videos",
  );
}

export function extractMediaJobsFromMessages(messages: Message[]) {
  const toolCallIds = new Set(
    messages
      .filter((message) => message.type === "ai")
      .flatMap((message) => message.tool_calls ?? [])
      .filter(
        (toolCall) =>
          (toolCall.name === "generate_video" ||
            toolCall.name === "edit_video" ||
            toolCall.name === "generate_video_from_first_frame" ||
            toolCall.name === "generate_video_from_reference_image" ||
            toolCall.name === "merge_storyboard_videos") &&
          toolCall.id,
      )
      .map((toolCall) => toolCall.id!),
  );

  if (toolCallIds.size === 0) {
    return [];
  }

  const jobs: MediaJob[] = [];
  const seen = new Set<string>();
  for (const message of messages) {
    if (
      message.type !== "tool" ||
      !message.tool_call_id ||
      !toolCallIds.has(message.tool_call_id)
    ) {
      continue;
    }

    for (const job of [
      ...readMediaJobsPayload(message.additional_kwargs),
      ...readMediaJobsPayload(safeJsonParse(extractTextFromMessage(message))),
    ]) {
      if (!seen.has(job.id)) {
        seen.add(job.id);
        jobs.push(job);
      }
    }
  }

  return jobs;
}

export type ImageGenerationReferenceAsset = {
  asset_id: string;
  missing?: boolean;
  title: string;
  asset_type: string;
  preview_url: string;
  description: string;
  category: string;
  tags: string[];
};

export type ImageGenerationConfirmation = {
  type: "image_generation_confirmation";
  prompt: string;
  aspect_ratio: string;
  count: number;
  style_preset: string;
  negative_prompt: string;
  reference_assets: ImageGenerationReferenceAsset[];
};

export function extractImageGenerationConfirmationsFromMessages(
  messages: Message[],
) {
  const toolCallIds = new Set(
    messages
      .filter((message) => message.type === "ai")
      .flatMap((message) => message.tool_calls ?? [])
      .filter(
        (toolCall) =>
          toolCall.name === "prepare_image_generation" && toolCall.id,
      )
      .map((toolCall) => toolCall.id!),
  );

  if (toolCallIds.size === 0) {
    return [];
  }

  const confirmations: ImageGenerationConfirmation[] = [];
  for (const message of messages) {
    if (
      message.type !== "tool" ||
      !message.tool_call_id ||
      !toolCallIds.has(message.tool_call_id)
    ) {
      continue;
    }

    const additionalPayload = readImageGenerationConfirmationPayload(
      message.additional_kwargs,
    );
    if (additionalPayload) {
      confirmations.push(additionalPayload);
      continue;
    }

    const contentPayload = readImageGenerationConfirmationPayload(
      safeJsonParse(extractTextFromMessage(message)),
    );
    if (contentPayload) {
      confirmations.push(contentPayload);
    }
  }

  return confirmations;
}

function extractGeneratedMediaFromMessages(
  messages: Message[],
  toolName: string | string[],
  payloadKey: "generated_images" | "generated_videos",
) {
  const toolNames = Array.isArray(toolName) ? toolName : [toolName];
  const toolCallIds = new Set(
    messages
      .filter((message) => message.type === "ai")
      .flatMap((message) => message.tool_calls ?? [])
      .filter((toolCall) => toolNames.includes(toolCall.name) && toolCall.id)
      .map((toolCall) => toolCall.id!),
  );

  if (toolCallIds.size === 0) {
    return [];
  }

  const files: string[] = [];
  for (const message of messages) {
    if (
      message.type !== "tool" ||
      !message.tool_call_id ||
      !toolCallIds.has(message.tool_call_id)
    ) {
      continue;
    }

    const additionalMedia = readGeneratedMediaPayload(
      message.additional_kwargs,
      payloadKey,
    );
    files.push(...additionalMedia);

    const contentMedia = readGeneratedMediaPayload(
      safeJsonParse(extractTextFromMessage(message)),
      payloadKey,
    );
    files.push(...contentMedia);
  }

  return [...new Set(files)];
}

function readImageGenerationConfirmationPayload(
  value: unknown,
): ImageGenerationConfirmation | null {
  if (!value || typeof value !== "object") {
    return null;
  }
  const record = value as Record<string, unknown>;
  const nestedPayload = record.image_generation_confirmation;
  const payload =
    record.type === "image_generation_confirmation"
      ? record
      : typeof nestedPayload === "object" && nestedPayload !== null
        ? (nestedPayload as Record<string, unknown>)
        : null;

  if (payload?.type !== "image_generation_confirmation") {
    return null;
  }

  const prompt = typeof payload.prompt === "string" ? payload.prompt : "";
  if (!prompt.trim()) {
    return null;
  }

  return {
    type: "image_generation_confirmation",
    prompt,
    aspect_ratio:
      typeof payload.aspect_ratio === "string" ? payload.aspect_ratio : "1:1",
    count: typeof payload.count === "number" ? payload.count : 1,
    style_preset:
      typeof payload.style_preset === "string" ? payload.style_preset : "",
    negative_prompt:
      typeof payload.negative_prompt === "string"
        ? payload.negative_prompt
        : "",
    reference_assets: readImageGenerationReferenceAssets(
      payload.reference_assets,
    ),
  };
}

function readImageGenerationReferenceAssets(
  value: unknown,
): ImageGenerationReferenceAsset[] {
  if (!Array.isArray(value)) {
    return [];
  }
  return value.flatMap((item) => {
    if (!item || typeof item !== "object") {
      return [];
    }
    const asset = item as Record<string, unknown>;
    const assetId = typeof asset.asset_id === "string" ? asset.asset_id : "";
    if (!assetId) {
      return [];
    }
    return [
      {
        asset_id: assetId,
        missing: asset.missing === true,
        title: typeof asset.title === "string" ? asset.title : assetId,
        asset_type:
          typeof asset.asset_type === "string" ? asset.asset_type : "",
        preview_url:
          typeof asset.preview_url === "string" ? asset.preview_url : "",
        description:
          typeof asset.description === "string" ? asset.description : "",
        category: typeof asset.category === "string" ? asset.category : "",
        tags: Array.isArray(asset.tags)
          ? asset.tags.filter((tag): tag is string => typeof tag === "string")
          : [],
      },
    ];
  });
}

function safeJsonParse(text: string | undefined) {
  if (!text) {
    return null;
  }
  try {
    return JSON.parse(text);
  } catch {
    return null;
  }
}

function readGeneratedImagesPayload(value: unknown) {
  return readGeneratedMediaPayload(value, "generated_images");
}

function readMediaJobsPayload(value: unknown): MediaJob[] {
  if (!value || typeof value !== "object") {
    return [];
  }
  const mediaJobs = (value as Record<string, unknown>).media_jobs;
  if (!Array.isArray(mediaJobs)) {
    return [];
  }
  return mediaJobs.flatMap((item) => {
    if (!item || typeof item !== "object") {
      return [];
    }
    const record = item as Record<string, unknown>;
    const id = typeof record.id === "string" ? record.id : "";
    if (!id) {
      return [];
    }
    return [
      {
        id,
        thread_id: typeof record.thread_id === "string" ? record.thread_id : "",
        kind:
          record.kind === "video_edit"
            ? "video_edit"
            : record.kind === "video_first_frame"
              ? "video_first_frame"
              : "video_generation",
        title: typeof record.title === "string" ? record.title : "视频任务",
        status:
          record.status === "running" ||
          record.status === "succeeded" ||
          record.status === "failed"
            ? record.status
            : "queued",
        progress_label:
          typeof record.progress_label === "string"
            ? record.progress_label
            : "",
        parameters:
          record.parameters &&
          typeof record.parameters === "object" &&
          !Array.isArray(record.parameters)
            ? (record.parameters as Record<string, unknown>)
            : {},
        artifacts: Array.isArray(record.artifacts)
          ? record.artifacts.filter(
              (artifact): artifact is string => typeof artifact === "string",
            )
          : [],
        provider_task:
          record.provider_task &&
          typeof record.provider_task === "object" &&
          !Array.isArray(record.provider_task)
            ? (record.provider_task as Record<string, unknown>)
            : {},
        error: typeof record.error === "string" ? record.error : "",
        created_at:
          typeof record.created_at === "string" ? record.created_at : "",
        updated_at:
          typeof record.updated_at === "string" ? record.updated_at : "",
        started_at:
          typeof record.started_at === "string" ? record.started_at : "",
        completed_at:
          typeof record.completed_at === "string" ? record.completed_at : "",
        duration_ms:
          typeof record.duration_ms === "number"
            ? record.duration_ms
            : undefined,
      },
    ];
  });
}

function readGeneratedMediaPayload(
  value: unknown,
  payloadKey: "generated_images" | "generated_videos",
) {
  if (!value || typeof value !== "object") {
    return [];
  }
  const generatedMedia = (value as Record<string, unknown>)[payloadKey];
  if (!Array.isArray(generatedMedia)) {
    return [];
  }
  return generatedMedia.flatMap((item) => {
    if (typeof item === "string") {
      return [item];
    }
    if (
      item &&
      typeof item === "object" &&
      typeof (item as { path?: unknown }).path === "string"
    ) {
      return [(item as { path: string }).path];
    }
    return [];
  });
}

export function hasSubagent(message: AIMessage) {
  for (const toolCall of message.tool_calls ?? []) {
    if (toolCall.name === "task") {
      return true;
    }
  }
  return false;
}

export function findToolCallResult(toolCallId: string, messages: Message[]) {
  for (const message of messages) {
    if (message.type === "tool" && message.tool_call_id === toolCallId) {
      const content = extractTextFromMessage(message);
      if (content) {
        return content;
      }
    }
  }
  return undefined;
}

export function isHiddenFromUIMessage(message: Message) {
  const content = extractTextFromMessage(message);
  return (
    message.additional_kwargs?.hide_from_ui === true ||
    (typeof message.name === "string" &&
      HIDDEN_CONTROL_MESSAGE_NAMES.has(message.name)) ||
    (message.type === "human" &&
      content.includes("<slash_skill_activation>") &&
      stripUploadedFilesTag(content).length === 0)
  );
}

/**
 * Represents a file stored in message additional_kwargs.files.
 * Used for optimistic UI (uploading state) and structured file metadata.
 */
export interface FileInMessage {
  filename: string;
  size: number; // bytes
  path?: string; // virtual path, may not be set during upload
  status?: "uploading" | "uploaded";
}

/**
 * Strip backend-injected human context tags from message content.
 * Kept under its historical name because callers use it for uploaded-file
 * display cleanup.
 */
export function stripUploadedFilesTag(content: string): string {
  return content
    .replace(/<(uploaded_files|slash_skill_activation)>[\s\S]*?<\/\1>/g, "")
    .trim();
}

/**
 * Tag names that backend middlewares wrap around internal payloads before
 * letting them ride along inside LangGraph message ``content``.
 *
 * These markers are *not* user copy — they come from:
 *
 * - ``UploadsMiddleware`` → ``<uploaded_files>``
 * - ``SkillActivationMiddleware`` → ``<slash_skill_activation>``
 * - ``DynamicContextMiddleware`` → ``<system-reminder>`` (carrying
 *   ``<memory>`` / ``<current_date>`` inside)
 * - ``TodoListMiddleware`` / ``LoopDetectionMiddleware`` style reminders
 *   live in ``hide_from_ui`` HumanMessages, but their inner payload uses
 *   the same tag vocabulary.
 *
 * The primary export filter is {@link isHiddenFromUIMessage}. This list is
 * the defence-in-depth strip for any message that — by middleware bug,
 * provider quirk, or merge-conflict regression — slips through without
 * its ``hide_from_ui`` flag set.
 */
export const INTERNAL_MARKER_TAGS = [
  "uploaded_files",
  "slash_skill_activation",
  "system-reminder",
  "memory",
  "current_date",
] as const;

const INTERNAL_MARKER_RE = new RegExp(
  `<(${INTERNAL_MARKER_TAGS.join("|")})>[\\s\\S]*?</\\1>`,
  "g",
);

/**
 * Strip every known backend-injected marker from message content.
 *
 * Intended for the chat export path where a marker leaking through is a
 * privacy regression. UI render paths should keep using
 * {@link stripUploadedFilesTag} — they receive ``hide_from_ui`` messages
 * via a separate filter and the narrower function avoids stripping content
 * a user might legitimately type into a meta-discussion (e.g. asking the
 * model about its own ``<memory>`` system).
 */
export function stripInternalMarkers(content: string): string {
  return content.replace(INTERNAL_MARKER_RE, "").trim();
}

export function parseUploadedFiles(content: string): FileInMessage[] {
  // Match <uploaded_files>...</uploaded_files> tag
  const uploadedFilesRegex = /<uploaded_files>([\s\S]*?)<\/uploaded_files>/;
  // eslint-disable-next-line @typescript-eslint/prefer-regexp-exec
  const match = content.match(uploadedFilesRegex);

  if (!match) {
    return [];
  }

  const uploadedFilesContent = match[1];

  // Check if it's "No files have been uploaded yet."
  if (uploadedFilesContent?.includes("No files have been uploaded yet.")) {
    return [];
  }

  // Check if the backend reported no new files were uploaded in this message
  if (uploadedFilesContent?.includes("(empty)")) {
    return [];
  }

  // Parse file list
  // Format: - filename (size)\n  Path: /path/to/file
  const fileRegex = /- ([^\n(]+)\s*\(([^)]+)\)\s*\n\s*Path:\s*([^\n]+)/g;
  const files: FileInMessage[] = [];
  let fileMatch;

  while ((fileMatch = fileRegex.exec(uploadedFilesContent ?? "")) !== null) {
    files.push({
      filename: fileMatch[1].trim(),
      size: parseInt(fileMatch[2].trim(), 10) ?? 0,
      path: fileMatch[3].trim(),
    });
  }

  return files;
}
