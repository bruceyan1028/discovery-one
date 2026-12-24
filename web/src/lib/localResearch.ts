import type { Article } from "../articles";
import type { Answer, Exchange, Prompt, Source, Step } from "./harness";

// Only the caller's in-memory snapshot is searchable. Never follow article URLs.
const normalize = (text: string) => text.normalize("NFKC").toLowerCase().replace(/\s+/g, " ").trim();
const headline = (a: Article) => a.title || a.originalTitle || "未命名资料";
const limit = 4;

function safeLink(raw?: string) {
  if (!raw || !/^https?:\/\//i.test(raw) || /[\s\\]/.test(raw)) return "";
  try {
    const url = new URL(raw);
    return url.username || url.password ? "" : url.href;
  } catch {
    return "";
  }
}

function keywords(text: string) {
  const query = normalize(text.slice(0, 4000))
    .replace(/请问|帮我|查找|搜索|检索|查询|介绍|总结|概括|分析|对比|比较|解释|关于|最近|近期|最新|一周|有哪些|有什么|如何|什么|进展|变化|领域|方案|一下|这段话|[的和与及吗]/g, " ")
    .replace(/\b(the|an|and|of|in|compare|about|what|how|is|are|please|show|me)\b/g, " ");
  const words = query.match(/[a-z0-9]+(?:[.-][a-z0-9]+)*|\p{Script=Han}{2,}/gu) ?? [];
  const terms = new Set<string>();
  for (const word of words) {
    if (word.length === 1 && word !== "x") continue;
    terms.add(word);
    if (word.length > 3 && /^\p{Script=Han}/u.test(word) && Intl.Segmenter) {
      const segments = new Intl.Segmenter("zh", { granularity: "word" }).segment(word);
      for (const { segment } of segments) if (segment.length >= 2) terms.add(segment);
    }
    if (terms.size >= 8) break;
  }
  return [...terms].slice(0, 8);
}

function rank(articles: readonly Article[], terms: string[]) {
  // Literal matching only. Word boundaries keep "AI" from matching "chair".
  const patterns = terms.map((term) => {
    const escaped = term.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    return new RegExp(/^[a-z0-9]/.test(term) ? "\\b" + escaped + "s?\\b" : escaped);
  });
  return articles
    .map((article) => {
      const title = normalize(article.title + " " + (article.originalTitle ?? ""));
      const source = normalize(article.source);
      const summary = normalize(article.summary);
      const score = patterns.reduce((sum, p, i) => {
        const weight = p.test(title) ? 3 : p.test(source) ? 2 : p.test(summary) ? 1 : 0;
        // For "AI 监管", prefer AI-specific policy hits without admitting every AI article.
        return sum + (terms.length > 1 && terms[i] === "ai" ? weight / 4 : weight);
      }, 0);
      return { article, score };
    })
    .filter(({ score }) => score >= 1)
    .sort((a, b) => b.score - a.score)
    .map(({ article }) => article);
}

export function localMentions(articles: readonly Article[], query: string) {
  const key = normalize(query);
  const items = new Map<string, string>();
  for (const a of articles) {
    const text = [a.title, a.originalTitle, a.source, a.summary].join(" ");
    if (a.id && !items.has(a.id) && normalize(text).includes(key)) items.set(a.id, headline(a));
    if (items.size === 6) break;
  }
  return Array.from(items, ([signal_id, title]) => ({ signal_id, title }));
}

// Resolve only the contiguous list after the qualifier, using the previous turn's IDs.
// Missing or malformed references must never fall through to a wider search.
function references(question: string) {
  const text = normalize(question).replaceAll("【", "[").replaceAll("】", "]");
  const qualifier = /(?:仅|只)(?:能)?\s*(?:根据|依据|基于|看|用|参考|分析|阅读|引用)?\s*(?:资料|来源|第)?\s*(?=\[)|\bonly\s+(?:based on\s+)?(?=\[)/.exec(text);
  let rest = qualifier ? text.slice(qualifier.index + qualifier[0].length) : text.match(/\[\s*\d+\s*\].*/)?.[0];
  if (!rest) return;
  const ids = new Set<number>();
  while (rest.startsWith("[")) {
    const group = /^\[\s*(\d{1,3}(?:\s*[,、]\s*\d{1,3})*)\s*\]/.exec(rest);
    if (!group) return [];
    for (const id of group[1].split(/[,、]/)) ids.add(Number(id));
    rest = rest.slice(group[0].length).replace(/^\s*(?:[,、和与及]|and)?\s*/, "");
  }
  return [...ids];
}

// Brackets and emphasis in an excerpt are text, not new citation links or UI markup.
const plain = (text: string) =>
  text.replace(/\s+/g, " ").trim().replace(/\[(\d+)\]/g, "［$1］").replaceAll("**", "＊＊");

function excerpt(article: Article, terms: string[]) {
  const text = plain(article.summary);
  if (!text) return "快照仅收录标题，没有摘要。";
  const normalized = normalize(text);
  const hit = terms.map((term) => normalized.indexOf(term)).find((pos) => pos >= 0) ?? 0;
  const start = Math.max(0, Math.min(hit - 50, text.length - 220));
  return (start ? "…" : "") + text.slice(start, start + 220) + (start + 220 < text.length ? "…" : "");
}

export function localResearch(
  articles: readonly Article[],
  prompt: Prompt,
  turns: readonly Exchange[],
): Answer {
  const started = performance.now();
  const records = new Map<string, Article>();
  for (const a of articles) if (a.id && !records.has(a.id)) records.set(a.id, a);
  const steps: Step[] = [];
  const sources: Source[] = [];
  let found = 0;
  const finish = (text: string) => ({
    answer: "本地检索 · 仅查当前页面快照，未调用模型\n\n" + text,
    research: { steps, sources, found, seconds: (performance.now() - started) / 1000 },
  });
  if (!records.size) return finish("当前页面还没有加载资料，请稍后再试。");

  const refs = references(prompt.question);
  const mentions = [...new Set(prompt.mentions)];
  const terms = keywords(prompt.question);
  let matches: Article[];
  if (refs || mentions.length) {
    const previous = turns.at(-1)?.research?.sources ?? [];
    const ids = refs ? refs.map((n) => previous.find((s) => s.id === n)?.recordId) : mentions;
    if (refs && (!refs.length || refs.some((n) => n < 1 || n > limit) || ids.includes(undefined))) {
      return finish("上一轮没有这个引用编号，请核对后重试。");
    }
    if (!refs && ids.length > 3) return finish("一次最多指定三条资料。");
    matches = ids.flatMap((id) => (id ? records.get(id) ?? [] : []));
    if (matches.length !== ids.length) return finish("指定资料已不在本页快照中，请重新选择。");
    steps.push({ label: refs ? "仅查看上轮指定编号" : "仅查看指定资料", status: "done", count: matches.length });
  } else if (prompt.quote.trim()) {
    const quote = normalize(prompt.quote);
    matches = [...records.values()].filter((a) =>
      [a.title, a.originalTitle, a.summary].some((text) => text && normalize(text).includes(quote)),
    );
    steps.push({ label: "在快照标题和摘要中查找划选文字", status: "done", count: matches.length });
  } else {
    if (!terms.length) return finish("请输入具体关键词，或用 @ 指定资料。");
    matches = rank([...records.values()], terms);
    steps.push({ label: "匹配标题、来源和摘要", status: "done", queries: terms, count: matches.length });
  }
  found = matches.length;
  if (!found) return finish("当前快照未找到匹配资料。请换个关键词，或用 @ 指定资料。");
  const results = matches.slice(0, limit).map((a, i) => {
    const id = refs?.[i] ?? i + 1;
    const title = plain(headline(a));
    sources.push({
      id,
      recordId: a.id,
      title,
      source: a.source,
      date: "页面快照",
      url: safeLink(a.url),
      depth: a.summary.trim() ? "摘要" : "仅标题",
      cited: true,
    });
    const highlights = !refs && !mentions.length && prompt.quote.trim() ? [normalize(prompt.quote)] : terms;
    return `[${id}] **${title}**\n${excerpt(a, highlights)}`;
  });
  steps.push({ label: "摘录快照资料", status: "done", count: results.length });
  return finish(results.join("\n\n"));
}
