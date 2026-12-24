import type { Article } from "../articles";
import type { Thread } from "./harness";

export const searchKey = (value: string) => value.normalize("NFKC").trim().toLowerCase().replace(/\s+/g, " ");

export function recentThreads(threads: readonly Thread[], query: string) {
  const key = searchKey(query);
  return threads.filter(({ turns }) =>
    turns.some(
      ({ question, answer }) => !key || searchKey(question).includes(key) || searchKey(answer).includes(key),
    ),
  );
}

const headline = (article: Article) => searchKey(article.title + " " + (article.originalTitle ?? ""));

// Rank the in-memory list once per open article, independently of the search box.
export function relatedArticles(articles: readonly Article[], currentId?: string) {
  const current = articles.find((article) => article.id === currentId);
  const terms = new Set<string>();
  if (current) {
    // Overlapping pairs let short Chinese terms match within an unspaced title.
    const words = headline(current).match(/[a-z0-9]{2,}|\p{Script=Han}{2,}/gu) ?? [];
    for (const word of words) {
      if (/^\p{Script=Han}/u.test(word)) {
        for (let i = 1; i < word.length; i++) terms.add(word.slice(i - 1, i + 1));
      } else if (!/^(the|and|for|with|in|of|on|to|an|is|it|from|how|what)$/.test(word)) terms.add(word);
    }
  }
  const patterns = [...terms]
    .slice(0, 24)
    .map((word) => new RegExp(/^[a-z0-9]/.test(word) ? "\\b" + word + "\\b" : word));
  const seen = new Set<string>();
  const rows = [];
  for (const article of articles) {
    if (!article.id || seen.has(article.id)) continue;
    seen.add(article.id);
    const title = headline(article);
    const summary = searchKey(article.summary);
    let score = 0;
    if (article === current) score = Infinity;
    else if (current) {
      for (const term of patterns) score += term.test(title) ? 4 : term.test(summary) ? 1 : 0;
      if (article.source && article.source === current.source) score += 0.5;
      if (article.cat === current.cat) score += 0.25;
    }
    rows.push({ article, score, text: [title, searchKey(article.source), summary].join(" ") });
  }
  return rows.sort((a, b) => b.score - a.score || a.article.age - b.article.age);
}
