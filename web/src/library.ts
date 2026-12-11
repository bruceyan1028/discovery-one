/** one place to look up any story, whether it came from the platform feed or a channel */
import { ARTICLES, type Article } from "./articles";
import { CHANNEL_ARTICLES } from "./channels";

/** stories from the live snapshot; kept apart so the demo build still works */
let live: Article[] = [];
let views = new Map<string, unknown>();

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
  views = new Map();
  for (const item of items) if (item.view) views.set(item.id, item.view);
};

/** add one payload fetched after the snapshot, without dropping the rest */
export const registerView = (id: string, view: unknown) => {
  views.set(id, view);
};

export const liveView = (id: string): unknown => views.get(id);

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
