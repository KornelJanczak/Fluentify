import { getServiceUrl } from "@/infrastructure/http/client";
import type { Inspector } from "./api";

export type StudyChatStreamValues = {
  reply?: string;
  inline_inspector?: Inspector;
  inspection_request_id?: string;
};

export type StreamStudyChatRunParams = {
  threadId: string;
  flashcardSetId: string;
  message: string;
  languageLevel: string;
  inspectionRequestId: string;
  accessToken: string;
  signal?: AbortSignal;
  onToken: (token: string) => void;
  onValues: (values: StudyChatStreamValues) => void;
};

export function getStreamError(error: unknown): string {
  return error instanceof Error
    ? error.message
    : "The live chat request failed.";
}

export function isInspectorPayload(content: string): boolean {
  const trimmed = content.trim();
  if (!trimmed.startsWith("{") || !trimmed.endsWith("}")) return false;
  try {
    const parsed = JSON.parse(trimmed) as Record<string, unknown>;
    return Boolean(
      parsed &&
        typeof parsed === "object" &&
        "original_message" in parsed &&
        "errors" in parsed,
    );
  } catch {
    return false;
  }
}

export async function streamStudyChatRun({
  threadId,
  flashcardSetId,
  message,
  languageLevel,
  inspectionRequestId,
  accessToken,
  signal,
  onToken,
  onValues,
}: StreamStudyChatRunParams): Promise<void> {
  const baseUrl = getServiceUrl("chatGraph", { absolute: true }).replace(
    /\/+$/,
    "",
  );
  const response = await fetch(
    `${baseUrl}/threads/${encodeURIComponent(threadId)}/runs/stream`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${accessToken}`,
      },
      body: JSON.stringify({
        input: {
          messages: [{ role: "user", content: message }],
          flashcard_set_id: flashcardSetId,
          thread_id: threadId,
          language_level: languageLevel,
          inspection_request_id: inspectionRequestId,
        },
      }),
      signal,
    },
  );

  if (!response.ok || !response.body) {
    const payload = (await response.json().catch(() => null)) as {
      detail?: string;
    } | null;
    throw new Error(payload?.detail ?? "The live chat request failed.");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  const processEventBlock = (block: string) => {
    let eventName = "message";
    const dataLines: string[] = [];
    for (const line of block.split(/\r?\n/)) {
      if (line.startsWith("event:")) {
        eventName = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        dataLines.push(line.slice(5).trim());
      }
    }
    if (dataLines.length === 0) return;

    const rawData = dataLines.join("\n");
    const parsed = JSON.parse(rawData) as Record<string, unknown>;

    if (eventName === "messages") {
      const tokenText =
        typeof parsed.content === "string" ? parsed.content : "";
      if (tokenText && !isInspectorPayload(tokenText)) {
        onToken(tokenText);
      }
    } else if (eventName === "values") {
      onValues(parsed as StudyChatStreamValues);
    } else if (eventName === "error") {
      throw new Error(
        typeof parsed.detail === "string"
          ? parsed.detail
          : "The live chat request failed.",
      );
    }
  };

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const parts = buffer.split(/\r?\n\r?\n/);
    buffer = parts.pop() ?? "";
    for (const block of parts) {
      if (block.trim()) {
        processEventBlock(block);
      }
    }
  }

  if (buffer.trim()) {
    processEventBlock(buffer);
  }
}
