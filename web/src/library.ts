/** one place to look up any story, whether it came from the platform feed or a channel */
import { ARTICLES, type Article } from "./articles";
import { CHANNEL_ARTICLES } from "./channels";
import type { Essay, View } from "./readerContent";

/** stories from the live snapshot; kept apart so the demo build still works */
let live: Article[] = [];
type ReaderView = View & { readerRev?: number; readerSource?: string };
const views = new Map<string, ReaderView>();
const checkedAt = new Map<string, number>();
const RECHECK_MS = 10 * 60 * 1000; // Match the collection service's detail cache.

export const registerArticles = (items: Article[]) => {
  live = items;
};

/** add a story the board knows about but the snapshot may not carry (an older brief item) */
export const registerArticle = (article: Article) => {
  if (live.some((a) => a.id === article.id)) return;
  live = [article, ...live];
};

/** the reader payload the backend built for a story, when the snapshot carried one */
export const registerViews = (items: { id: string; view?: unknown }[]) => {
  views.clear();
  checkedAt.clear();
  for (const item of items) if (item.view) views.set(item.id, item.view as ReaderView);
};

/** Preserve fetched reader details and cooldowns during a background feed refresh. */
export function refreshViews(items: { id: string; view?: unknown }[]) {
  const retained = new Set(items.map((a) => a.id));
  for (const id of views.keys()) if (!retained.has(id)) views.delete(id);
  for (const id of checkedAt.keys()) if (!retained.has(id)) checkedAt.delete(id);
  for (const item of items) {
    if (item.view && !views.has(item.id)) views.set(item.id, item.view as ReaderView);
  }
}

export const liveView = (id: string) => views.get(id);

const textLength = (text: string) => typeof text === "string" ? text.trim().length : 0;
const cellsLength = (cells: string[]) =>
  Array.isArray(cells) ? cells.reduce((sum, cell) => sum + textLength(cell), 0) : 0;

/** Compare only source material. A cover, AI commentary and appended translations can dwarf it. */
export function essayBodyLength(view: Essay) {
  if (!Array.isArray(view.blocks) || /摘要|未获取|受限|仅有中文|无法获取/.test(view.note ?? "")) return 0;
  let chars = 0;
  let analysis = false;
  for (const block of view.blocks) {
    if (block?.t === "h") {
      if (block.id === "analysis") analysis = true;
      if (/^body-/.test(block.id)) {
        if (["未对齐的译文", "中文译文", "随文媒体"].includes(block.title)) break;
        analysis = false;
      }
      // Earlier live snapshots put generated sections before this heading.
      if (/^sec\d+$/.test(block.id) && block.title === "Full text") chars = 0;
      continue;
    }
    if (analysis) continue;
    switch (block?.t) {
      case "p": case "quote": case "eq": case "code":
        chars += textLength(block.text);
        break;
      case "list": chars += cellsLength(block.items); break;
      case "table":
        chars += cellsLength(block.head);
        if (Array.isArray(block.rows)) for (const row of block.rows) chars += cellsLength(row);
        break;
      case "video": if (block.videoId || block.src) chars++; break;
      case "sheet": if (block.frames?.length) chars++; break;
    }
  }
  return chars;
}

export function currentEssay(view: ReaderView, previous?: ReaderView) {
  if (view.kind !== "essay" || typeof view.readerRev !== "number" || view.readerRev < 5) return false;
  const chars = essayBodyLength(view);
  if (!chars) return false;
  const saved = previous?.kind === "essay" ? essayBodyLength(previous) : 0;
  if (chars < saved) {
    if (/截断|不完整/.test(view.note ?? "")) return false;
    if (view.blocks.some((b) => b && typeof b === "object" && "truncated" in b && b.truncated === true)) return false;
  }
  // Match the service's safeguard against a short error page replacing a full article.
  return !(saved >= 300 && chars < 180 && chars * 4 < saved);
}

/** On open, recheck stale snapshots and incomplete articles while leaving their text visible. */
export function needsViewCheck(id: string, isArticle: boolean) {
  const view = views.get(id);
  if (!view) return true;
  if (!isArticle || view.kind !== "essay") return false;
  if (!view.note && view.readerSource !== "snapshot" && currentEssay(view)) return false;
  const checked = checkedAt.get(id);
  return checked === undefined || Date.now() - checked >= RECHECK_MS;
}

/** A failed background upgrade keeps the previous snapshot through the cooldown. */
export const registerView = (id: string, view?: ReaderView) => {
  if (view) views.set(id, view);
  checkedAt.set(id, Date.now());
};

export const findArticle = (id: string): Article =>
  live.find((a) => a.id === id) ??
  ARTICLES.find((a) => a.id === id) ??
  CHANNEL_ARTICLES.find((a) => a.id === id) ??
  live[0] ??
  ARTICLES[0];

/** true only for stories the live snapshot actually carries on the board */
export const hasLiveArticle = (id: string): boolean => live.some((a) => a.id === id);

/** where a story came from: the source's own page, an X profile, or a search for the title */
export const originalHref = (a: Article): string | null => {
  if (a.url) return a.url;
  const enc = encodeURIComponent(a.title);
  if (a.source === "Discovery One Journal") return null;
  if (a.source.startsWith("@")) return `https://x.com/${a.source.slice(1)}`;
  if (a.source.startsWith("arXiv")) return `https://arxiv.org/search/?query=${enc}&searchtype=all`;
  if (a.source === "news.ycombinator.com") return `https://hn.algolia.com/?q=${enc}`;
  const sites: [RegExp, string][] = [
    [/^Stratechery/, "https://stratechery.com"],
    [/^The New Yorker/, "https://www.newyorker.com"],
    [/^Paul Graham/, "https://paulgraham.com"],
    [/^Acquired/, "https://www.acquired.fm"],
    [/^Latent Space/, "https://www.latent.space"],
    [/^Two Minute Papers/, "https://www.youtube.com/@TwoMinutePapers"],
    [/^Veritasium/, "https://www.youtube.com/@veritasium"],
    [/^科技爱好者周刊/, "https://github.com/ruanyf/weekly"],
    [/^影视飓风/, "https://space.bilibili.com/946974"],
  ];
  for (const [re, url] of sites) if (re.test(a.source)) return url;
  return `https://www.google.com/search?q=${enc}`;
};
