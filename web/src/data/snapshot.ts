/** The workbench's live data: one JSON document written by the pipeline each run.
 *
 * Resolution order: an inlined `window.__DISCOVERY_ONE_DATA__` (single-file build),
 * then `./data/discovery-one.json` (served next to the app), then the demo modules.
 */
import { CATS, type Article, type CatId } from "../articles";
import { isGitHubPages } from "../lib/hosting";
import type { Channel } from "../channels";
import type { MarketId } from "../daily";
import type { TencentMarket } from "../lib/tencent";
import type { ChannelIntro, Source, SourceGroup } from "../sources";
import { readableTitle } from "../lib/title";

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
  /** the story's cover image, resolved by the pipeline from the page or the reader payload */
  image?: string | null;
  score?: number | null;
  ai_points?: string[];
  /** reader payload the pipeline built for this story */
  view?: unknown;
  /** channel ids this source is dedicated to; those stories stay off the platform feeds */
  dedicated?: string[] | null;
  channelOnly?: boolean;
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
  schema: "discovery-one.snapshot";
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
  /** quotes and minute series baked for the static mirror, when the API is absent */
  stocks?: Partial<Record<MarketId, TencentMarket>>;
  /** the static mirror carries only the board's stories here; the channel
   * feeds arrive from data/articles/<cat>.json after first paint */
  partial?: boolean;
  feedCounts?: Partial<Record<CatId, number>>;
};

declare global {
  interface Window {
    __DISCOVERY_ONE_DATA__?: unknown;
  }
}

export const isSnapshot = (value: unknown): value is Snapshot =>
  !!value &&
  typeof value === "object" &&
  (value as { schema?: string }).schema === "discovery-one.snapshot" &&
  Array.isArray((value as Snapshot).articles) && Array.isArray((value as Snapshot).channels) &&
  Array.isArray((value as Snapshot).sources?.groups) && !!(value as Snapshot).daily;

const paths = (name: string) => isGitHubPages() ? [`./data/${name}`] : [`./data/${name}`, `../data/${name}`];

export async function loadSnapshot(): Promise<Snapshot | null> {
  if (typeof window !== "undefined" && isSnapshot(window.__DISCOVERY_ONE_DATA__)) {
    return window.__DISCOVERY_ONE_DATA__;
  }
  const tried: string[] = [];
  try {
    // Try current dir first (for /app/index.html), then parent (for /index.html)
    for (const path of paths("discovery-one.json")) {
      tried.push(path);
      const res = await fetch(path, { cache: "no-cache", signal: AbortSignal.timeout(45_000) });
      if (!res.ok) continue;
      const json: unknown = await res.json();
      if (isSnapshot(json)) return json;
    }
  } catch {
    // file:// or a server without the snapshot: the demo data stays in place
  }
  console.warn(`[Discovery One] snapshot not found (tried ${tried.join(", ")}); showing demo content`);
  return null;
}

export function toArticle(a: SnapshotArticle): Article {
  return {
    id: a.id,
    cat: a.cat,
    source: a.source,
    mark: a.mark,
    tone: a.tone,
    logo: a.logo,
    age: a.age,
    title: readableTitle(a.title, a.title_zh),
    originalTitle: a.title,
    summary: a.summary || a.ai_points?.[0] || "",
    unread: a.unread,
    url: a.url,
    image: a.image ?? null,
    dedicated: a.dedicated ?? null,
    channelOnly: a.channelOnly,
  };
}

export function toArticles(s: Snapshot): Article[] {
  return s.articles.map(toArticle);
}

/** one channel feed from the static mirror; the full list is too large for first paint */
export async function loadCatArticles(cat: CatId): Promise<SnapshotArticle[]> {
  for (const path of paths(`articles/${cat}.json`)) {
    try {
      const res = await fetch(path, { cache: "no-cache", signal: AbortSignal.timeout(45_000) });
      if (!res.ok) continue;
      const json: unknown = await res.json();
      if (Array.isArray(json)) return json as SnapshotArticle[];
    } catch {
      // no split files on this host: the full snapshot already carried every story
    }
  }
  return [];
}

/** Resolve the split Pages feed before replacing an already populated board.
 * A partial CDN rollout must not turn a working channel into an empty list. */
export async function completeFeeds(snapshot: Snapshot, onPartial?: (snapshot: Snapshot) => void): Promise<Snapshot | null> {
  if (!snapshot.partial) return snapshot;
  const cards = new Map(snapshot.articles.map((item) => [item.id, item]));
  const feeds = await Promise.all(CATS.map((cat) => loadCatArticles(cat.id)));
  let incomplete = false;
  for (const [index, rows] of feeds.entries()) {
    const cat = CATS[index].id;
    const expected = snapshot.feedCounts?.[cat];
    if (expected != null && (rows.length !== expected || rows.some((row) => row?.cat !== cat))) {
      incomplete = true;
      continue;
    }
    for (const row of rows) if (row?.id) cards.set(row.id, row);
  }
  if (incomplete || cards.size !== snapshot.counts.signals ||
      snapshot.channels.some((channel) => channel.items.some((id) => !cards.has(id)))) {
    // On the very first load, keep the valid sections available while another
    // platform is offline. Never replace an existing complete archive with this.
    if (cards.size > snapshot.articles.length) onPartial?.({ ...snapshot, articles: [...cards.values()] });
    return null;
  }
  return { ...snapshot, partial: false, articles: [...cards.values()] };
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
