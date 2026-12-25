import { accountKey } from "./account";
import type { Exchange, Prompt, Thread } from "./harness";
import type { ResearchView } from "./researchView";

export type Responder = "workspace" | "local" | "codex" | "claude";
export type Item = { signal_id: string; title: string };
export type Health = {
  workbench?: boolean;
  model_unavailable?: boolean;
  profiles?: { id: string; label: string }[];
  default_profile?: string;
  routes?: Record<string,string>;
  login_required?: boolean;
  pairing?: boolean;
  harness_enabled?: boolean;
  llm_enabled?: boolean;
  llm_simulated?: boolean;
  synthetic?: boolean;
};

export const responderNames = {
  workspace: "站内助手",
  local: "本地检索",
  codex: "Codex",
  claude: "Claude Code",
} as const;

export function responders(health?: Health, chosen?: Responder): Responder[] {
  if (health?.workbench) {
    if (health.login_required) return ["workspace", "codex", "claude"];
    // A model refresh must not change the destination of a local search draft.
    const builtins: Responder[] = chosen !== "local" && health.harness_enabled && health.llm_enabled
      ? ["workspace"]
      : ["workspace", "local"];
    return [...builtins, "codex", "claude"];
  }
  return [health?.harness_enabled && health.llm_enabled ? "workspace" : "local"];
}

export type HistoryScope = "workspace" | "local" | "simulation";

export function historyScope(responder: Responder, health: Health | null): HistoryScope {
  if (responder === "codex" || responder === "claude") return "workspace";
  return responder === "workspace" && (health?.llm_simulated || health?.synthetic) ? "simulation" : responder;
}

export function historyKey(responder: HistoryScope) {
  if (responder === "simulation") return "discovery-one.harness.simulated.v1";
  if (responder === "workspace") return "discovery-one.harness.v1";
  return "discovery-one.local-search.v1";
}

function parseThreads(raw: string | null, scope: HistoryScope): Thread[] {
  let saved: unknown;
  try {
    saved = JSON.parse(raw ?? "[]");
  } catch {
    return [];
  }
  if (!Array.isArray(saved)) return [];
  const responder = scope === "simulation" ? "workspace" : scope;
  return saved.flatMap((thread) => {
    if (typeof thread?.id !== "string" || !Array.isArray(thread.turns)) return [];
    const turns = thread.turns.filter(
      (turn: Exchange) =>
        typeof turn?.question === "string" &&
        typeof turn?.answer === "string" &&
        (turn.responder === responder ||
          (turn.responder === undefined && (responder === "workspace" || responder === "local"))) &&
        !!turn.simulated === (scope === "simulation"),
    );
    return turns.length ? [{ id: thread.id, turns }] : [];
  });
}

// Keep unpersisted changes in this panel, including an intentionally empty history.
export function createThreadStore(storageKey: (key: string) => string = accountKey) {
  const pending = new Map<HistoryScope, Thread[]>();
  return {
    load(scope: HistoryScope): Thread[] {
      const cached = pending.get(scope);
      if (cached) return cached;
      try {
        let raw = localStorage.getItem(storageKey(historyKey(scope)));
        if (scope === "simulation" && raw === null) raw = localStorage.getItem(storageKey(historyKey("workspace")));
        return parseThreads(raw, scope);
      } catch {
        return [];
      }
    },
    save(scope: HistoryScope, threads: Thread[]) {
      try {
        // Older workspaces stored tagged simulation turns together with real replies.
        // Preserve them before the first real edit replaces that shared record.
        if (scope === "workspace" && localStorage.getItem(storageKey(historyKey("simulation"))) === null) {
          const old = parseThreads(localStorage.getItem(storageKey(historyKey(scope))), "simulation");
          if (old.length) localStorage.setItem(storageKey(historyKey("simulation")), JSON.stringify(old));
        }
        localStorage.setItem(storageKey(historyKey(scope)), JSON.stringify(threads));
        pending.delete(scope);
        return true;
      } catch {
        pending.set(scope, threads);
        return false;
      }
    },
    hasPending(scope: HistoryScope) {
      return pending.has(scope);
    },
  };
}

export function composerMode(view: ResearchView, choice?: Prompt["mode"], draftMode?: Prompt["mode"]) {
  return choice ?? draftMode ?? (view === "page" ? "research" : "chat");
}

export const modeLabels = { chat: "普通问答", research: "深度研究" };
export const modeHints = {
  chat: "按需用 Exa 搜索网页或查阅站内资料",
  research: "按需检索 Exa 与站内资料，比较证据并核对来源",
};

export function commandsFor(responder: Responder, hasSource: boolean) {
  if (responder === "local")
    return [
      ["检索", "查找相关资料", ""],
      ["来源", "按来源或标题查找", ""],
    ] as const;
  return [
    [
      "总结",
      "提炼核心观点",
      hasSource ? "概括所选资料的三个核心观点，并列出依据。" : "请用三点总结以下内容，并列出依据。\n",
    ],
    [
      "解释",
      "解释概念和术语",
      hasSource
        ? "用通俗的话解释所选内容中的关键概念，并举例说明。"
        : "用通俗的话解释这个概念，并举例说明。\n",
    ],
    [
      "对比",
      "对比观点与分歧",
      hasSource ? "对比所选资料的观点，列出共识、分歧和各自的证据。" : "对比下面两项的异同和适用场景。\n",
    ],
    [
      "核对",
      "梳理依据和疑点",
      hasSource
        ? "把所选内容中的事实、推断和仍需核实的说法分别列出。"
        : "列出支持下述观点的证据和仍需核实的疑点。\n",
    ],
  ] as const;
}
