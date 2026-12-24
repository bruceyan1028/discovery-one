import { ApiError, getAdminToken } from "./api";

export type Source = {
  id: number;
  recordId: string;
  title: string;
  source: string;
  date: string;
  url: string;
  depth: string;
  cited: boolean;
};
export type Step = {
  label: string;
  status: "running" | "done" | "error";
  count?: number;
  depth?: string;
  queries?: string[];
  since?: string;
  until?: string;
};
export type Report = { steps: Step[]; sources: Source[]; found: number; seconds: number };
export type Answer = { answer: string; research?: Report; tools?: string[]; trace_id?: string };
export type Prompt = { question: string; mode: "chat" | "research"; mentions: string[]; quote: string };
export type Exchange = Answer & Prompt;
export type Thread = { id: string; turns: Exchange[] };
type Progress =
  | { type: "delta" | "notice"; text: string }
  | { type: "tool"; name: string }
  | { type: "tool_result"; name: string; ok: boolean }
  | ({ type: "step"; index: number } & Step);
type Frame = Progress | ({ type: "done" } & Answer) | { type: "error"; message: string };

export function traceId(value: unknown) {
  const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
  return typeof value === "string" && uuid.test(value) ? value : undefined;
}

// A visible, editable shortcut. The server is the sole authority on source scope.
const sourcePrefix = /^仅根据 \[[1-4]\] 回答，\s*/;

export function focusDraft(draft: string, sourceId: number) {
  return "仅根据 [" + sourceId + "] 回答，" + draft.trimStart().replace(sourcePrefix, "");
}

export function emptyDraft(draft: string) {
  return !draft.trim().replace(sourcePrefix, "");
}

export function historyFor(turns: Exchange[], mode: Prompt["mode"]) {
  return turns.slice(mode === "research" ? -4 : -12).map(({ question, answer, research }) => ({
    question,
    answer: answer.slice(0, 2000),
    sources: Object.fromEntries(research?.sources.map((s) => [s.id, s.recordId]) ?? []),
  }));
}

// Split after decoding so a chunk boundary can fall inside a Chinese character or an SSE line.
export async function readAnswer(
  body: ReadableStream<Uint8Array>,
  progress: (event: Progress) => void,
): Promise<Answer> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let pending = "";
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) throw new Error("连接中断，本轮未保存，请重试");
      const lines = (pending + decoder.decode(value, { stream: true })).split("\n");
      pending = lines.pop() ?? "";
      for (const line of lines) {
        if (!line.startsWith("data:")) continue;
        const event: Frame = JSON.parse(line.slice(5));
        if (event.type === "error") throw new Error(event.message);
        if (event.type === "done")
          return {
            answer: event.answer,
            research: event.research,
            tools: event.tools,
            trace_id: traceId(event.trace_id),
          };
        progress(event);
      }
    }
  } finally {
    await reader.cancel().catch(() => {});
  }
}

export async function ask(
  prompt: Prompt,
  turns: Exchange[],
  signal: AbortSignal,
  progress: (event: Progress) => void,
) {
  const token = getAdminToken();
  const res = await fetch("/api/ai/ask-stream", {
    method: "POST",
    signal,
    redirect: "error",
    headers: { "Content-Type": "application/json", ...(token ? { Authorization: "Bearer " + token } : {}) },
    body: JSON.stringify({ ...prompt, history: historyFor(turns, prompt.mode) }),
  });
  if (!res.ok) {
    const data = await res.json().catch(() => null);
    throw new ApiError(
      typeof data?.detail === "string" ? data.detail : "请检查问题长度和引用的资料",
      res.status,
    );
  }
  if (!res.body || !res.headers.get("content-type")?.includes("text/event-stream")) {
    throw new Error("需要连接 Discovery One API 才能提问");
  }
  return readAnswer(res.body, progress);
}
