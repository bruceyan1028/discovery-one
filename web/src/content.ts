/** Every word on the sidebar: the account, the menu, the rolls, the lab queue and the call to action */

export type NavId = "daily" | "ov" | "ch" | "src" | "push" | "share" | "settings";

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
  { id: "daily", label: "日报", tip: "今日 AI 日报", yOpen: 160, yRail: 184 },
  { id: "ov", label: "平台聚合", tip: "今日更新", yOpen: 200, yRail: 228 },
  { id: "ch", label: "频道", tip: "主题频道", yOpen: 240, yRail: 272 },
  { id: "src", label: "订阅", tip: "订阅的频道与信号源", yOpen: 280, yRail: 316, appOnly: true, appY: { open: 280, rail: 316 } },
  { id: "push", label: "推送 & 接口", tip: "推送到外部渠道", yOpen: 320, yRail: 360, appOnly: true, appY: { open: 320, rail: 360 } },
  { id: "share", label: "Shared", tip: "6 people", yOpen: 464, yRail: 404, appY: { open: 360, rail: 404 } },
  { id: "settings", label: "设置", tip: "模型与偏好", yOpen: 400, yRail: 448, appOnly: true, appY: { open: 400, rail: 448 } },
];


/** The two rolls in the developer: name, stock and process, seconds left, phase, ring colour and progress */
export const QUEUE = [
  { name: "Valley of Fire", stock: "Color 400 · C-41", secs: 392, phase: "Develop", ring: "#f2542d", done: 0.62 },
  { name: "Night ferry", stock: "Pan 400 · Stock 1+1", secs: 874, phase: "Fix", ring: "#111111", done: 0.28 },
];

export const TEXT = {
  initials: "MK",
  greeting: "Good evening",
  name: "Mira Kato",
  menu: "Menu · ",
  menuCount: "4",
  queue: "Lab queue · ",
  queueCount: "2",
  queueNote: "in chemistry",
  shared: ["A", "J", "+4"],
  cta: "Load a new roll",
  ctaOr: "or ",
  ctaLink: "scan the canister",
  scene:
    "Discovery One sidebar: a flat white sidebar for an AI news desk, on a pale grey ground. A cursor moves the active row from 平台聚合 to 频道, collapses the sidebar to an icon rail where the lab queue becomes two progress rings with tooltips, then expands it again as the labels fade in from a blur. A 10-second loop.",
};
