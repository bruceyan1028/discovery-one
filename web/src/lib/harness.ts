const INTERNAL_API = import.meta.env.MODE === "pages" ? "/disabled" : "/api/" + String.fromCharCode(119, 111, 114, 107, 98, 101, 110, 99, 104);
import type { Upload } from "./uploads";
import type { Responder } from "./copilot";
import { ApiError } from "./api";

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
export type Workflow = {
  engine: "langgraph" | "native";
  nodes: string[];
  elapsed_ms?: Record<string, number>;
  durations_ms?: number[];
};
export type Report = { steps: Step[]; sources: Source[]; found: number; web_found?: number; seconds: number; workflow?: Workflow };
export type Citation = { id: number; title: string; source: string; url: string };
export type Answer = {
  citations?: Citation[];
  answer: string;
  research?: Report;
  workflow?: Workflow;
  tools?: string[];
  trace_id?: string;
};
export type Prompt = { question: string; mode: "chat" | "research"; mentions: string[]; quote: string };
export type Exchange = Answer & Prompt & { modelLabel?: string; attachmentNames?: string[]; responder?: Responder; simulated?: boolean };
export type Thread = { id: string; turns: Exchange[] };
export type Progress =
  | { type: "delta" | "notice"; text: string }
  | { type: "tool"; name: string }
  | { type: "tool_result"; name: string; ok: boolean }
  | ({ type: "workflow" } & Workflow)
  | ({ type: "step"; index: number } & Step);
type Frame = Progress | ({ type: "done" } & Answer) | { type: "error"; message: string; trace_id?: string };

const labels: Record<string, string> = {
  chat_model: "分析问题",
  chat_tools: "调用工具",
  scope: "范围",
  plan: "规划",
  search: "检索",
  select: "筛选",
  read: "阅读",
  report: "作答",
  citations: "核对引用",
};

const toolNames = new Map([
  ["web_search", "搜索网页"],
  ["web_fetch", "读取网页"],
  ["search_signals", "检索站内资料"],
  ["get_signal", "阅读资料"],
  ["stats", "查询统计"],
  ["get_brief", "阅读简报"],
  ["list_briefs", "查找简报"],
  ["list_channels", "查找频道"],
  ["get_channel", "读取频道"],
  ["list_entities", "查找跟踪对象"],
  ["get_tracked_entity", "读取跟踪对象"],
]);

export function toolLabel(name: string) {
  return toolNames.get(name) ?? "查询资料";
}

export function researchDuration(ms?: number) {
  if (typeof ms !== "number" || !Number.isFinite(ms) || ms < 0) return "";
  if (ms < 1) return "＜1 ms";
  return ms < 1000 ? Math.round(ms) + " ms" : (ms / 1000).toFixed(1) + " 秒";
}

// Use only the path actually reported by the server. Older turns have no path.
export function workflowPath(flow?: Workflow) {
  if (!flow || !["langgraph", "native"].includes(flow.engine)) return;
  const { nodes } = flow;
  if (!Array.isArray(nodes) || !nodes.length) return;
  if (!nodes.every((n) => typeof n === "string" && Object.hasOwn(labels, n))) return;
  return nodes.map((n, i) =>
    n === "chat_model" && nodes[i - 1] === "chat_tools" ? "整理结果" : labels[n],
  );
}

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

// Both modes use the same thread. Do not forward native session handles,
// file data, tool outputs or diagnostic fields to the workspace model.
export function historyFor(turns: Exchange[]) {
  const history = turns.slice(-30).map(({ question, answer, research, quote }) => ({
    question,
    answer: answer.slice(0, 8000),
    ...(quote && { quote }),
    sources: Object.fromEntries(research?.sources.map((s) => [s.id, s.recordId]) ?? []),
  }));
  let remaining = 48000;
  for (let index = history.length - 1; index >= 0; index--) {
    const turn = history[index];
    remaining -= turn.question.length + turn.answer.length + (turn.quote?.length ?? 0);
    if (remaining < 0) return history.slice(index + 1);
  }
  return history;
}

export function requestFor(prompt: Prompt, turns: Exchange[]) {
  return {
    mode: prompt.mode,
    question: prompt.question,
    mentions: prompt.mentions,
    quote: prompt.quote,
    history: historyFor(turns.filter(t => !t.responder || t.responder === "workspace")),
  };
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
        if (event.type === "error") {
          const id = traceId(event.trace_id);
          throw new Error(id ? event.message + "\n追踪 ID " + id : event.message);
        }
        if (event.type === "done")
          return {
            answer: event.answer,
            research: event.research,
            workflow: event.workflow,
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
  files: Upload[] = [],
  profile = "",
) {
  const res = await fetch(INTERNAL_API + "/ai/ask-stream", {
    credentials: "same-origin",
    method: "POST",
    signal,
    redirect: "error",
    headers: { "Content-Type": "application/json",  },
    body: JSON.stringify({ ...requestFor(prompt, turns), ...(files.length && { files }), ...(profile && { profile }) }),
  });
  if (!res.ok) {
    if (res.status === 413) throw new Error("附件超出服务端大小限制，请缩小文件");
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
