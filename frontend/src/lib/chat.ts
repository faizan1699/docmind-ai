import { apiFetch, ApiError } from "@/lib/api";
import type { Citation } from "@/lib/types";

export type ChatMeta = {
  conversation_id: string;
  user_message_id: string;
  title: string;
};

export type ChatDone = {
  message_id: string;
  usage: { prompt_tokens: number; completion_tokens: number; total_tokens: number };
  latency_ms: number | null;
};

export type ChatHandlers = {
  onMeta?: (meta: ChatMeta) => void;
  onToken?: (delta: string) => void;
  onCitations?: (citations: Citation[]) => void;
  onDone?: (done: ChatDone) => void;
  onError?: (message: string) => void;
};

function parseEvent(block: string): { event: string; data: unknown } | null {
  let event = "message";
  const dataLines: string[] = [];
  for (const line of block.split(/\r?\n/)) {
    if (line.startsWith("event:")) {
      event = line.slice(6).trim();
    } else if (line.startsWith("data:")) {
      dataLines.push(line.slice(5).trimStart());
    }
  }
  if (!dataLines.length) return null;
  const raw = dataLines.join("\n");
  try {
    return { event, data: JSON.parse(raw) };
  } catch {
    return { event, data: raw };
  }
}

export async function streamChat(
  conversationId: string,
  content: string,
  handlers: ChatHandlers,
  signal?: AbortSignal,
): Promise<void> {
  const response = await apiFetch("/api/v1/chat/conversations/" + conversationId + "/messages", {
    method: "POST",
    body: JSON.stringify({ content }),
    signal,
    headers: { Accept: "text/event-stream" },
  });

  if (!response.ok) {
    let message = "The answer could not be generated.";
    try {
      const payload = (await response.json()) as { error?: { message?: string } };
      message = payload.error?.message ?? message;
    } catch {
      // Keep the fallback message.
    }
    throw new ApiError(message, "chat_failed", response.status);
  }
  if (!response.body) {
    throw new ApiError("Streaming is not supported by this browser.", "stream_unsupported");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  const dispatch = (block: string) => {
    const parsed = parseEvent(block);
    if (!parsed) return;
    if (parsed.event === "meta") {
      handlers.onMeta?.(parsed.data as ChatMeta);
    } else if (parsed.event === "token") {
      const delta = (parsed.data as { delta?: string }).delta;
      if (delta) handlers.onToken?.(delta);
    } else if (parsed.event === "citations") {
      handlers.onCitations?.(parsed.data as Citation[]);
    } else if (parsed.event === "done") {
      handlers.onDone?.(parsed.data as ChatDone);
    } else if (parsed.event === "error") {
      handlers.onError?.((parsed.data as { message?: string }).message ?? "Generation failed.");
    }
  };

  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let boundary = buffer.indexOf("\n\n");
      while (boundary >= 0) {
        const block = buffer.slice(0, boundary);
        buffer = buffer.slice(boundary + 2);
        if (block.trim()) dispatch(block);
        boundary = buffer.indexOf("\n\n");
      }
    }
    buffer += decoder.decode();
    if (buffer.trim()) dispatch(buffer);
  } finally {
    reader.releaseLock();
  }
}
