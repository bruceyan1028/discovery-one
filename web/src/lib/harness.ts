import type { Upload, ModelChoice } from "./uploads";
import { agentRequest, type LocalAgent, type Responder } from "./copilot";
import { devHost, hostedWorkbench, publicWorkbench } from "./hosting";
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
export type Workflow = {
  engine: "langgraph" | "native";
  nodes: string[];
  elapsed_ms?: Record<string, number>;
  durations_ms?: number[];
};
export type Report = { steps: Step[]; sources: Source[]; found: number; web_found?: number; seconds: number; workflow?: Workflow };
export type Citation = { id: number; title: string; source: string; url: string };
export type Answer = {
  native?: { session_id: string; resume_token: string };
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

export function resumeCommand(turn: Exchange) {
  const id = traceId(turn.native?.session_id);
  if (!id) return;
  if (turn.responder === "claude") return "cd ~/.discovery-one/claude && claude --resume " + id;
  if (turn.responder === "codex")
    return 'cd ~/.discovery-one/codex && CODEX_HOME="$HOME/.discovery-one/codex-home" codex resume ' + id;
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
  local = false,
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
            ...(local && event.native && traceId(event.native.session_id) &&
              /^[a-f0-9]{32}$/.test(event.native.resume_token) && {
                native: { session_id: event.native.session_id, resume_token: event.native.resume_token },
              }),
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
  agent?: LocalAgent,
  pairing = "",
  files: Upload[] = [],
  model = "",
  effort = "",
) {
  if (agent && (publicWorkbench() || hostedWorkbench())) throw new Error("请使用本机助手连接");
  const remote = publicWorkbench();
  if (remote && !pairing) throw new Error("请先连接 Dev");
  const hosted = hostedWorkbench();
  const endpoint = remote || hosted
    ? (remote ? devHost : "") + "/workbench/ai/ask-stream"
    : agent ? "/api/ai/agent-stream" : "/api/ai/ask-stream";
  const token = remote ? pairing : hosted ? "" : getAdminToken();
  const res = await fetch(endpoint, {
    credentials: remote ? "omit" : "same-origin",
    method: "POST",
    signal,
    redirect: "error",
    headers: { "Content-Type": "application/json", ...(token ? { Authorization: "Bearer " + token } : {}) },
    body: JSON.stringify({
      ...(agent ? agentRequest(agent, prompt, turns) : requestFor(prompt, turns)),
      ...(files.length && {files}), ...(agent && model && {model}), ...(agent && effort && {effort}),
    }),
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
  return readAnswer(res.body, progress, !!agent);
}

const bridgeRoot = "http://127.0.0.1:18743/";
const localPost = {
  method: "POST", credentials: "omit", redirect: "error", referrerPolicy: "no-referrer",
  headers: { "Content-Type": "application/json" },
} as const;

export class BridgeOffline extends Error {}

export async function connectAgent(agent: LocalAgent, signal: AbortSignal) {
  const response = await fetch(bridgeRoot + agent + "/connect", {
    ...localPost, signal: AbortSignal.any([signal, AbortSignal.timeout(94000)]),
  }).catch(() => {
    throw new BridgeOffline("未检测到 Discovery One 助手，请打开本机助手并允许浏览器访问本地网络。");
  });
  if (response.status === 403) throw new Error("未获得本机授权");
  if (response.status === 404) throw new Error("请先安装并登录对应的本机客户端");
  if (response.status === 409) throw new Error("请先完成当前授权");
  if (!response.ok) throw new Error("本机授权失败");
  const { token, models, default: selected, effort, protocol } = await response.json();
  if (typeof token !== "string" || !/^[A-Za-z0-9_-]{43}$/.test(token)) throw new Error("本机授权无效");
  try {
    await bridgeAnswer(agent, token, signal);
    return { token, models: (Array.isArray(models) ? models : []) as ModelChoice[],
      selected: String(selected || ""), effort: String(effort || ""), protocol: Number(protocol || 1) };
  } catch (error) {
    disconnectAgent(agent, token);
    throw error;
  }
}

export function disconnectAgent(agent: LocalAgent, token: string) {
  void fetch(bridgeRoot + agent + "/disconnect", {
    ...localPost, headers: { ...localPost.headers, Authorization: "Bearer " + token },
    body: JSON.stringify({ agent, question: "断开" }), keepalive: true,
  }).catch(() => {});
}

export async function bridgeAnswer(
  agent: LocalAgent,
  code: string,
  signal: AbortSignal,
  turn?: { protocol?: number; progress?: (event: Progress) => void; model?: string; effort?: string; files?: Upload[]; prompt: Prompt; turns: Exchange[]; articles: readonly import("../articles").Article[] },
): Promise<Answer> {
  if (!hostedWorkbench() || !code) throw new Error("请先验证本机助手");
  const request = turn
    ? agentRequest(agent, turn.prompt, turn.turns, turn.protocol)
    : { agent, question: "只回复 OK", mentions: [] };
  const citations: Citation[] = [];
  const signals = request.mentions.map((id, index) => {
    const article = turn?.articles.find((item) => item.id === id);
    if (!article) throw new Error("所选资料已失效，请重新选择");
    if (article.url && /^https?:\/\//i.test(article.url))
      citations.push({ id: index + 1, title: article.title, source: article.source, url: article.url });
    return {
      title: article.title.slice(0, 300),
      source: article.source.slice(0, 300),
      summary: article.summary.slice(0, 2000),
    };
  });
  const response = await fetch(bridgeRoot + agent + (turn ? "/ask" : "/verify"), {
    ...localPost,
    headers: { Authorization: "Bearer " + code, "Content-Type": "application/json" },
    signal: AbortSignal.any([signal, AbortSignal.timeout(turn ? 250000 : 130000)]),
    body: JSON.stringify({ ...request, mentions: [], signals,
      ...(turn?.model && { model: turn.model }), ...(turn?.effort && { effort: turn.effort }),
      ...(turn?.files?.length && { files: turn.files }) }),
  }).catch(() => {
    throw new Error("无法连接本机助手，请检查本机助手和浏览器的本地网络权限");
  });
  if (response.status === 413) throw new Error("附件过大，请缩小文件");
  if (response.status === 422 || response.status === 400) throw new Error("请检查模型、推理强度或附件格式");
  if (response.status === 401) throw new Error("本机授权已过期，请重新连接");
  if (response.status === 403) throw new Error("请重新授权所选助手");
  if (!response.ok || !response.body || !response.headers.get("content-type")?.includes("text/event-stream"))
    throw new Error("本机助手未能处理请求");
  const result = await readAnswer(response.body, turn?.progress ?? (() => {}), true);
  if (!result.answer?.trim() || (!turn && result.answer.trim() !== "OK"))
    throw new Error("本机助手未返回预期回答，请重新验证");
  return { ...result, citations };
}
