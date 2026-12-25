/**
 * Theme: three modes — light, dark and system (the automatic one: light 06:00–18:00, dark through the evening and
 * night, on the host's clock). A pick lasts for the session (sessionStorage); `?theme=light|dark` forces one.
 */
import { setDark } from "./palette";

export type Theme = "light" | "dark";
export type Mode = "light" | "dark" | "system";

const KEY = "discovery-one-mode";
const LEGACY = "discovery-one-theme";
const meta = (c: string) => document.querySelector('meta[name="theme-color"]')?.setAttribute("content", c);

/** the hours that count as day, on the host's own clock: dark from 18:00 to 06:00 */
const DAY_FROM = 6;
const DAY_TO = 18;
const clockTheme = (): Theme => {
  const h = new Date().getHours();
  return h >= DAY_FROM && h < DAY_TO ? "light" : "dark";
};

const storedMode = (): Mode | null => {
  try {
    const q = new URLSearchParams(location.search).get("theme");
    if (q === "dark" || q === "light") return q;
    const v = sessionStorage.getItem(KEY);
    return v === "light" || v === "dark" || v === "system" ? v : null;
  } catch {
    return null;
  }
};

let mode: Mode = "system";

export const getMode = (): Mode => mode;
export const getTheme = (): Theme =>
  document.documentElement.dataset.theme === "dark" ? "dark" : "light";

const resolve = (): Theme => (mode === "light" ? "light" : mode === "dark" ? "dark" : clockTheme());

const paint = () => {
  const t = resolve();
  document.documentElement.dataset.theme = t;
  setDark(t === "dark");
  meta(t === "dark" ? "#0d0d0f" : "#e9e9eb");
  // a paused or recorded page doesn't redraw by itself: draw the current moment again
  window.dispatchEvent(new Event("discovery-one-theme"));
};

export function setMode(m: Mode, save = true) {
  mode = m;
  if (save) {
    try {
      sessionStorage.setItem(KEY, m);
    } catch {
      /* storage blocked: the choice just lasts for this visit */
    }
  }
  paint();
}

/** the D key flips between the two explicit modes */
export const toggleTheme = () => setMode(getTheme() === "dark" ? "light" : "dark");

if (typeof document !== "undefined") {
  // older versions kept a picked theme in localStorage (it would override the clock forever): drop it once
  try {
    localStorage.removeItem(LEGACY);
  } catch {
    /* storage blocked: nothing to clean */
  }
  mode = storedMode() ?? "system";
  paint();

  /** in the automatic mode, keep the page with the clock: every minute, and whenever it comes back on screen */
  const syncClock = () => {
    if (mode === "system") paint();
  };
  setInterval(syncClock, 60_000);
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") syncClock();
  });

  window.addEventListener("keydown", (e) => {
    if (e.defaultPrevented || e.isComposing) return;
    if (e.target instanceof HTMLElement && (e.target.isContentEditable || e.target.matches("input, textarea, select"))) return;
    if (e.key === "d" || e.key === "D") {
      if (!e.metaKey && !e.ctrlKey && !e.altKey) toggleTheme();
    }
  });
}
