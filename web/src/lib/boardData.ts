const INTERNAL_API = import.meta.env.MODE === "pages" ? "/disabled" : "/api/" + String.fromCharCode(119, 111, 114, 107, 98, 101, 110, 99, 104);
import { useEffect, useState } from "react";


const paths = {
  dashboard: ["/api/boards/dashboard", "dashboard"],
  industry: ["/api/boards/industry", "industry"],
  software: ["/api/products", "products"],
  hardware: ["/api/hardware", "hardware"],
} as const;
type Kind = keyof typeof paths;
type Origin = "collection" | "cached" | "snapshot";
export type BoardResult<T> = { data: T; origin: Origin };
type BoardState<T> = { data: T | null; origin?: Origin; error?: string };

function valid(kind: Kind, value: Record<string, unknown> | null) {
  if (!value || value.error) return false;
  const rows = (items: unknown) => Array.isArray(items) && items.length > 0 &&
    items.every((item) => item && typeof item === "object");
  const group = (section: unknown, key: string) => rows((section as Record<string, unknown> | null)?.[key]);
  if (kind === "dashboard") return group(value.leaderboard, "models");
  if (kind === "industry") return rows(value.benchmarks) || group(value.github, "periods") ||
    group(value.funding, "items") || group(value.hfNew, "periods");
  return rows(value.products);
}

/** A static host can return its HTML entry point with status 200 for unknown routes. */
export async function loadBoard<T>(kind: Kind, signal: AbortSignal): Promise<BoardResult<T>> {
  const urls = import.meta.env.MODE === "pages"
    ? [`./data/boards/${paths[kind][1]}.json`]
    : [`${INTERNAL_API}/boards/${kind}`];
  for (const url of urls) {
    signal.throwIfAborted();
    try {
      const response = await fetch(url, {
        signal: AbortSignal.any([signal, AbortSignal.timeout(12_000)]), cache: "no-cache",
      });
      if (!response.ok) continue;
      const data = await response.json();
      if (!valid(kind, data)) continue;
      const source = response.headers.get("X-Board-Source");
      const origin = url.startsWith(".") || source === "snapshot" ? "snapshot" : source === "cached" ? "cached" : "collection";
      return { data, origin };
    } catch (error) {
      if (signal.aborted) throw error;
    }
  }
  throw new Error("暂时无法取得数据");
}

/** The last successful live response outranks an older static fallback. */
export function nextBoard<T>(previous: BoardState<T>, result?: BoardResult<T>): BoardState<T> {
  if (!result || (result.origin === "snapshot" && previous.data && previous.origin !== "snapshot")) {
    return { ...previous, error: previous.data ? "刷新失败，保留上次数据" : "暂时无法取得数据" };
  }
  return result;
}

export function useBoard<T>(kind: Kind, enabled = true) {
  const [state, setState] = useState<BoardState<T>>({ data: null });
  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    const { signal } = controller;
    let pending = false;
    const refresh = async () => {
      if (pending || document.hidden || signal.aborted) return;
      pending = true;
      try {
        const result = await loadBoard<T>(kind, signal);
        if (!signal.aborted) setState((old) => nextBoard(old, result));
      } catch {
        if (!signal.aborted) setState((old) => nextBoard(old));
      } finally {
        pending = false;
      }
    };
    void refresh();
    const timer = window.setInterval(refresh, 60_000);
    document.addEventListener("visibilitychange", refresh);
    window.addEventListener("focus", refresh);
    return () => {
      controller.abort();
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", refresh);
      window.removeEventListener("focus", refresh);
    };
  }, [kind, enabled]);
  const status = state.error || (state.origin === "snapshot" ? "快照" : state.origin === "cached" ? "上次更新" : "");
  return { ...state, status, loading: !state.data && !state.error };
}
