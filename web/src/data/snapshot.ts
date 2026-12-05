/** The workbench's live data: one JSON document written by the pipeline each run.
 *
 * Resolution order: an inlined `window.__SAFELIGHT_DATA__` (single-file build),
 * then `./data/safelight.json` (served next to the app), then the demo modules.
 */
import type { Article, CatId } from "../articles";
import type { Channel } from "../channels";
import type { ChannelIntro, Source, SourceGroup } from "../sources";

export type SnapshotArticle = {
  id: string;
  cat: CatId;
  source: string;
  mark: string;
  tone: string;
  /** the source avatar path under public/logos/sources */
  logo?: string | null;
  age: number;
  title: string;
  title_zh?: string;
  summary: string;
  unread: boolean;
  url: string;
  published_at: string;
  content_type: string;
  view_type: string;
  score?: number | null;
  ai_points?: string[];
  /** the reader payload the pipeline built for this story */
  view?: unknown;
};

export type SnapshotChannel = {
  id: string;
  label: string;
  tone: string;
  blurb: string;
  weekly: number;
  subs: number;
  on: boolean;
  items: string[];
};

export type SnapshotSource = {
  id: string;
  name: string;
  handle: string;
  note: string;
  cadence: string;
  fresh: string;
  count: number;
  on: boolean;
  logo?: string | null;
  website?: string;
};

export type Snapshot = {
  schema: "safelight.snapshot";
  version: number;
  generated_at: string;
  snapshot_date: string;
  counts: { signals: number; sources: number; channels: number };
  articles: SnapshotArticle[];
  channels: SnapshotChannel[];
  sources: { groups: { cat: CatId; label: string; items: SnapshotSource[] }[] };
  daily: {
    date: string;
    hot: { id: string; heat: number }[];
    keywords: { term: string; term_zh?: string; heat: number; delta: number }[];
    top: { id: string; score: number; why: string; sources: { name: string; mark: string; tone: string; logo?: string | null }[] }[];
    stocks: { name: string; code: string; price: number; pct: number; market?: string; logo?: string }[];
    today_count?: number;
  };
  delivery: {
    channels: {
      id: string;
      name: string;
      enabled: boolean;
      config?: Record<string, string>;
      last?: { kind: string | null; status: string | null; detail: string | null; created_at: number | null } | null;
    }[];
  };
  mcp: { endpoint: string; tools: { name: string; desc: string }[] };
  skill: { name: string; version: string; endpoint: string; scopes: string[]; manifest: string };
};

declare global {
  interface Window {
    __SAFELIGHT_DATA__?: unknown;
  }
}

export const isSnapshot = (value: unknown): value is Snapshot =>
  !!value &&
  typeof value === "object" &&
  (value as { schema?: string }).schema === "safelight.snapshot";

export async function loadSnapshot(): Promise<Snapshot | null> {
  if (typeof window !== "undefined" && isSnapshot(window.__SAFELIGHT_DATA__)) {
    return window.__SAFELIGHT_DATA__;
  }
  try {
    // Try current dir first (for /app/index.html), then parent (for /index.html)
    let res = await fetch("./data/safelight.json", { cache: "no-store" });
    if (!res.ok) {
      res = await fetch("../data/safelight.json", { cache: "no-store" });
    }
    if (!res.ok) return null;
    const json: unknown = await res.json();
    return isSnapshot(json) ? json : null;
  } catch {
    // file:// or a server without the snapshot: the demo data stays in place
    return null;
  }
}

export function toArticles(s: Snapshot): Article[] {
  return s.articles.map((a) => ({
    id: a.id,
    cat: a.cat,
    source: a.source,
    mark: a.mark,
    tone: a.tone,
    logo: a.logo,
    age: a.age,
    title: a.title_zh || a.title,
    summary: a.summary || a.ai_points?.[0] || "",
    unread: a.unread,
    url: a.url,
  }));
}

export function toChannels(s: Snapshot): Channel[] {
  return s.channels.map((c) => ({ id: c.id, label: c.label, tone: c.tone, items: c.items }));
}

export function toIntros(s: Snapshot): ChannelIntro[] {
  return s.channels.map((c) => ({
    id: c.id,
    label: c.label,
    tone: c.tone,
    blurb: c.blurb,
    weekly: c.weekly,
    subs: c.subs,
    on: c.on,
  }));
}

export function toGroups(s: Snapshot): SourceGroup[] {
  return s.sources.groups.map((g) => ({
    cat: g.cat,
    items: g.items.map(
      (item): Source => ({
        id: item.id,
        name: item.name,
        handle: item.handle,
        note: item.note,
        cadence: item.cadence,
        fresh: item.fresh,
        count: item.count,
        on: item.on,
        logo: item.logo,
        website: item.website,
      }),
    ),
  }));
}
