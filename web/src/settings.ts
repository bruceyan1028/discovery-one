/** 设置: the personal model APIs and the preferences that ride on them, kept in this browser */
import { apiGet, apiPost } from "./lib/api";

export type ProviderId = "anthropic" | "openai" | "gemini" | "deepseek" | "custom";

export type Provider = {
  id: ProviderId;
  name: string;
  mark: string;
  tone: string;
  /** the provider's real logo under public/logos */
  logo?: string;
  kind: string;
  enabled: boolean;
  baseUrl: string;
  model: string;
  key: string;
};

export type CustomModel = {
  id: string;
  name: string;
  /** OpenAI-compatible endpoint */
  baseUrl: string;
  model: string;
  key: string;
};

export type TaskKey = "summary" | "score" | "push" | "translate";

export const TASKS: { key: TaskKey; label: string; desc: string }[] = [
  { key: "summary", label: "摘要生成", desc: "抓取完成后为文章生成 AI 摘要" },
  { key: "score", label: "日报评分", desc: "每天聚合后为条目打分、排评分榜" },
  { key: "push", label: "推送内容", desc: "生成发往飞书、钉钉、邮件等渠道的摘要" },
  { key: "translate", label: "标题翻译", desc: "把英文标题翻译成中文标题" },
];

export type ModelSettings = {
  providers: Provider[];
  customModels: CustomModel[];
  /** which model each chain uses: a provider id, or a custom model id */
  routes: Record<TaskKey, string>;
  defaultId: ProviderId;
  /** the sampling temperature used for summaries and scores */
  temperature: number;
  autoSummary: boolean;
  autoScore: boolean;
};

export const DEFAULT_SETTINGS: ModelSettings = {
  providers: [
    {
      id: "anthropic",
      name: "Anthropic",
      mark: "A",
      tone: "#d97757",
      logo: "logos/anthropic.svg",
      kind: "Claude API",
      enabled: true,
      baseUrl: "https://api.anthropic.com",
      model: "claude-sonnet-5-5",
      key: "sk-ant-api03-demo-4f2a9c6e8b1d",
    },
    {
      id: "openai",
      name: "OpenAI",
      mark: "O",
      tone: "#111111",
      logo: "logos/providers/openai.png",
      kind: "Responses API",
      enabled: true,
      baseUrl: "https://api.openai.com/v1",
      model: "gpt-5.2",
      key: "sk-proj-demo-7c3e0a5d9f2b",
    },
    {
      id: "gemini",
      name: "Google Gemini",
      mark: "G",
      tone: "#4285f4",
      logo: "logos/providers/gemini.svg",
      kind: "Generative Language",
      enabled: false,
      baseUrl: "https://generativelanguage.googleapis.com/v1beta",
      model: "gemini-3-pro",
      key: "",
    },
    {
      id: "deepseek",
      name: "DeepSeek",
      mark: "D",
      tone: "#4d6bfe",
      logo: "logos/providers/deepseek.png",
      kind: "OpenAI 兼容",
      enabled: false,
      baseUrl: "https://api.deepseek.com/v1",
      model: "deepseek-v3.2",
      key: "",
    },
    {
      id: "custom",
      name: "自定义",
      mark: "·",
      tone: "#6b7280",
      kind: "OpenAI 兼容端点",
      enabled: false,
      baseUrl: "",
      model: "",
      key: "",
    },
  ],
  customModels: [
    {
      id: "cm-glm",
      name: "glm-5.3-mb",
      baseUrl: "https://open.bigmodel.cn/api/paas/v4",
      model: "glm-5.3-mb",
      key: "demo-glm-3f1a7c9e",
    },
    {
      id: "cm-sol",
      name: "gpt-5.6-sol",
      baseUrl: "https://api.sol.example/v1",
      model: "gpt-5.6-sol",
      key: "demo-sol-8b2d4f6a",
    },
  ],
  routes: { summary: "anthropic", score: "anthropic", push: "openai", translate: "cm-glm" },
  defaultId: "anthropic",
  temperature: 0.3,
  autoSummary: true,
  autoScore: true,
};

const KEY = "discovery-one-preferences-v2";

/** merge what is stored over the defaults, so new fields always exist */
export const loadSettings = (): ModelSettings => {
  try {
    const raw = localStorage.getItem(KEY);
    if (!raw) return DEFAULT_SETTINGS;
    const parsed = JSON.parse(raw) as Partial<ModelSettings>;
    const providers = DEFAULT_SETTINGS.providers.map((base) => {
      const saved = parsed.providers?.find((p) => p.id === base.id);
      return saved ? { ...base, ...saved } : base;
    });
    return {
      providers,
      customModels: Array.isArray(parsed.customModels) ? parsed.customModels : DEFAULT_SETTINGS.customModels,
      routes: { ...DEFAULT_SETTINGS.routes, ...(parsed.routes ?? {}) },
      defaultId: parsed.defaultId ?? DEFAULT_SETTINGS.defaultId,
      temperature: typeof parsed.temperature === "number" ? parsed.temperature : DEFAULT_SETTINGS.temperature,
      autoSummary: parsed.autoSummary ?? DEFAULT_SETTINGS.autoSummary,
      autoScore: parsed.autoScore ?? DEFAULT_SETTINGS.autoScore,
    };
  } catch {
    return DEFAULT_SETTINGS;
  }
};

export const saveSettings = (s: ModelSettings) => {
  try {
    // Only non-sensitive preferences persist. Endpoint URLs can contain tokens too.
    const { routes, temperature, autoSummary, autoScore, defaultId } = s;
    localStorage.setItem(KEY, JSON.stringify({ routes, temperature, autoSummary, autoScore, defaultId }));
    return true;
  } catch {
    return false;
  }
};

export const maskKey = (v: string) => (v.length <= 10 ? "••••••" : `${v.slice(0, 6)}••••••${v.slice(-4)}`);

/** the model the local server actually runs: shows a masked key, never the value */
export type ServerModel = {
  provider: string;
  base_url: string;
  model: string;
  enabled: boolean;
  key_set: boolean;
  key_masked: string;
};

export const loadServerModel = async (): Promise<ServerModel | null> => {
  try {
    return await apiGet<ServerModel>("/api/settings/model");
  } catch {
    return null;
  }
};

/** write the default provider to the server; an empty key keeps the stored one */
export const saveServerModel = (p: {
  provider: string;
  base_url: string;
  model: string;
  api_key?: string;
}) => apiPost<ServerModel>("/api/settings/model", p);

export const testServerModel = () => apiPost<{ ok: boolean; model: string }>("/api/settings/model/test");

/** one dependency the pipeline reads (Jina, X, YouTube, 行情…) */
export type DependencyItem = {
  key: string;
  label: string;
  secret: boolean;
  placeholder: string;
  set: boolean;
  value: string;
  masked: string;
};

export type DependencyGroup = { label: string; items: DependencyItem[] };

export const loadDependencies = () => apiGet<{ groups: DependencyGroup[] }>("/api/settings/dependencies");

export const saveDependencies = (values: Record<string, string>) =>
  apiPost<{ groups: DependencyGroup[] }>("/api/settings/dependencies", { values });

/** a stand-in for the usage the backend will report: today's aggregate and the latest runs */
export type UsageRun = {
  id: string;
  at: string;
  task: TaskKey;
  model: string;
  inTok: number;
  outTok: number;
  ms: number;
  ok: boolean;
};

export const USAGE_TODAY = { calls: 42, inTok: 128_420, outTok: 36_210, cost: 0.68 };

export const TASK_USAGE: Record<TaskKey, { calls: number; inTok: number; outTok: number; cost: number; last: string }> = {
  summary: { calls: 24, inTok: 86_240, outTok: 21_480, cost: 0.41, last: "今天 14:32" },
  score: { calls: 9, inTok: 22_360, outTok: 6_120, cost: 0.14, last: "今天 13:05" },
  push: { calls: 6, inTok: 12_880, outTok: 5_940, cost: 0.09, last: "今天 08:30" },
  translate: { calls: 3, inTok: 6_940, outTok: 2_670, cost: 0.04, last: "今天 09:18" },
};

export const RECENT_RUNS: UsageRun[] = [
  { id: "r1", at: "14:32", task: "summary", model: "claude-sonnet-5-5", inTok: 4_120, outTok: 860, ms: 2_840, ok: true },
  { id: "r2", at: "14:30", task: "summary", model: "claude-sonnet-5-5", inTok: 3_880, outTok: 792, ms: 2_610, ok: true },
  { id: "r3", at: "13:05", task: "score", model: "claude-sonnet-5-5", inTok: 2_640, outTok: 680, ms: 1_920, ok: true },
  { id: "r4", at: "09:18", task: "translate", model: "glm-5.3-mb", inTok: 2_310, outTok: 890, ms: 1_480, ok: true },
  { id: "r5", at: "08:30", task: "push", model: "gpt-5.2", inTok: 2_080, outTok: 990, ms: 2_050, ok: true },
  { id: "r6", at: "08:12", task: "summary", model: "gpt-5.6-sol", inTok: 4_460, outTok: 910, ms: 3_120, ok: false },
];
