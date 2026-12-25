import { apiGet, apiPost } from "./lib/api";

export const protocols = {
  chat: "OpenAI Chat Completions",
  anthropic: "Anthropic Messages",
  responses: "OpenAI Responses",
  gemini: "Gemini",
};
export type Protocol = keyof typeof protocols;

export function requestUrl(base: string, protocol: Protocol, model: string) {
  if (!base) return "";
  if (protocol === "gemini") {
    const root = base.replace(/\/(v1|v1beta(?:\/openai)?)$/, "");
    const id = encodeURIComponent(model.trim().replace(/^models\//, "")) || "{model}";
    return root + "/v1beta/models/" + id + ":generateContent";
  }
  const suffix = { chat: "chat/completions", anthropic: "messages", responses: "responses" }[protocol];
  const needsVersion = (protocol !== "chat" && /^https:\/\/[^/]+$/.test(base));
  return base + (needsVersion ? "/v1/" : "/") + suffix;
}

export type Profile = { protocol?: Protocol; id: string; name: string; label: string; base_url: string; requires_api_key?: boolean };
export type ModelPanel = { default_profile: string; profiles: Profile[]; routes: Record<string, string> };
export const routes = [
  ["chat", "站内对话"],
  ["research", "深度研究"],
  ["subscription", "自动配置订阅"],
  ["summary", "文章摘要"],
  ["translate", "标题与摘要翻译"],
] as const;

export const providers = [
  {
    id: "anthropic",
    name: "Anthropic",
    mark: "A",
    tone: "#d97757",
    logo: "logos/anthropic.svg",
    baseUrl: "https://api.anthropic.com/v1",
  },
  {
    id: "openai",
    name: "OpenAI",
    mark: "O",
    tone: "#111111",
    logo: "logos/providers/openai.png",
    baseUrl: "https://api.openai.com/v1",
  },
  {
    id: "gemini",
    name: "Google Gemini",
    mark: "G",
    tone: "#4285f4",
    logo: "logos/providers/gemini.svg",
    baseUrl: "https://generativelanguage.googleapis.com/v1beta/openai",
  },
  {
    id: "deepseek",
    name: "DeepSeek",
    mark: "D",
    tone: "#4d6bfe",
    logo: "logos/providers/deepseek.png",
    baseUrl: "https://api.deepseek.com/v1",
  },
  {
    id: "custom",
    name: "企业网关",
    mark: "·",
    tone: "#6b7280",
    baseUrl: "",
  },
];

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

export const saveDependencies = (values: Record<string, string | null>) =>
  apiPost<{ groups: DependencyGroup[] }>("/api/settings/dependencies", { values });

// Keep the production form layout when no account configuration API is available.
function dependency(key:string,label:string,placeholder=""):DependencyItem {
  return {key,label,placeholder,secret:!placeholder,set:false,value:"",masked:""};
}

export const disconnectedGroups:DependencyGroup[]=[
  {label:"采集与检索",items:[
    dependency("jina_base","Jina 基础地址","https://r.jina.ai"),
    dependency("jina_api_key","Jina API Key"),
    dependency("x_api_base","X API 地址","https://api.x.com/2"),
    dependency("x_bearer_token","X Bearer Token"),
    dependency("youtube_api_key","YouTube API Key"),
  ]},
  {label:"行情",items:[
    dependency("stock_api_base","股票行情接口","https://qt.gtimg.cn"),
    dependency("stock_api_key","行情接口 Key（可选）"),
  ]},
];
