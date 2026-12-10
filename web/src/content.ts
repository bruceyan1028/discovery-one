/** Every word on the sidebar: the account, the menu, the rolls, the lab queue and the call to action */

export type NavId = "daily" | "ov" | "ch" | "insights" | "src" | "push" | "settings";

export type NavRow = {
  id: NavId;
  label: string;
  /** what the rail's tooltip says next to the name */
  tip: string;
  /** y in the open sidebar, then on the rail (the scripted demo's layout) */
  yOpen: number;
  yRail: number;
  /** a board the app has and the scripted demo doesn't: kept out of ?demo */
  appOnly?: boolean;
  /** the app's own y, when the extra rows move it (the demo keeps the original dots layout) */
  appY?: { open: number; rail: number };
};

export const NAV: NavRow[] = [
  { id: "ov", label: "平台聚合", tip: "今日更新", yOpen: 160, yRail: 184 },
  { id: "daily", label: "日报", tip: "今日 AI 日报", yOpen: 200, yRail: 228 },
  { id: "ch", label: "频道", tip: "主题频道", yOpen: 240, yRail: 272 },
  { id: "insights", label: "数据看板", tip: "模型榜单、融资与产品", yOpen: 280, yRail: 316 },
  { id: "src", label: "订阅", tip: "订阅的频道与信号源", yOpen: 320, yRail: 360, appOnly: true, appY: { open: 320, rail: 360 } },
  { id: "push", label: "推送 & 接口", tip: "推送到外部渠道", yOpen: 360, yRail: 404, appOnly: true, appY: { open: 360, rail: 404 } },
  { id: "settings", label: "设置", tip: "模型与偏好", yOpen: 400, yRail: 448, appOnly: true, appY: { open: 400, rail: 448 } },
];


/** The two pipeline stages in the sidebar: name, note, seconds (demo only), phase, ring colour and progress */
export const QUEUE = [
  { name: "采集 · 信号入库", stock: "sources → signals", secs: 0, phase: "已入库", ring: "#f2542d", done: 0.62 },
  { name: "分析 · 日报评分", stock: "signals → 候选榜", secs: 0, phase: "已评分", ring: "#111111", done: 0.28 },
];

export const TEXT = {
  initials: "发",
  greeting: "Good evening",
  name: "发现者",
  menu: "Menu · ",
  menuCount: "4",
  queue: "管线状态 · ",
  queueCount: "2",
  queueNote: "最新快照",
  cta: "Load a new roll",
  ctaOr: "or ",
  ctaLink: "scan the canister",
  scene:
    "Discovery One sidebar: a flat white sidebar for an AI news desk, on a pale grey ground. A cursor moves the active row from 平台聚合 to 频道, collapses the sidebar to an icon rail where the lab queue becomes two progress rings with tooltips, then expands it again as the labels fade in from a blur. A 10-second loop.",
};
