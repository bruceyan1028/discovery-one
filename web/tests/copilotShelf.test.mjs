import assert from "node:assert/strict";
import { after, test } from "node:test";
import { fileURLToPath } from "node:url";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { createServer } from "vite";

const vite = await createServer({
  root: fileURLToPath(new URL("../", import.meta.url)),
  configFile: false,
  server: { middlewareMode: true, hmr: false, watch: null },
  optimizeDeps: { noDiscovery: true, include: [] },
});
after(() => vite.close());
const { CopilotShelf } = await vite.ssrLoadModule("/src/components/CopilotShelf.tsx");
const { recentThreads, relatedArticles, searchKey } = await vite.ssrLoadModule("/src/lib/copilotShelf.ts");

const threads = [
  {
    id: "a",
    turns: [
      { question: "量化怎么选？", answer: "先看精度要求" },
      { question: "还有呢？", answer: "GPU  型号也重要" },
    ],
  },
  { id: "b", turns: [{ question: "推理延迟", answer: "..." }] },
];

function shelf(threads) {
  return renderToStaticMarkup(
    createElement(CopilotShelf, {
      threads,
      articles: [],
      selectedIds: [],
      local: true,
      prompts: ["查找相关文章"],
      onSelect: assert.fail,
      onAdd: assert.fail,
      onPrompt: assert.fail,
    }),
  );
}

test("the default shelf exposes three keyboard tabs and real threads, without rendering answer bodies", () => {
  const html = shelf(threads);
  assert.equal(html.match(/role="tab"/g).length, 3);
  assert.equal(html.match(/aria-selected="true"/g).length, 1);
  for (const value of ["最近对话", "相关资料", "快捷提问", "搜索对话", "量化怎么选？", "推理延迟", "2 轮"])
    assert.ok(html.includes(value), value);
  assert.doesNotMatch(html, /GPU|查找相关文章/);
  assert.ok(html.indexOf("量化怎么选？") < html.indexOf("推理延迟"));
});

test("empty history offers the supplied prompt without submitting a form", () => {
  const html = shelf([]);
  assert.match(html, /还没有对话/);
  assert.match(html, /aria-label="搜索对话"/);
  assert.doesNotMatch(html, /搜索快捷提问/);
  assert.match(html, /查找相关文章/);
  assert.doesNotMatch(html, /type="submit"|<form/);
});

test("search includes follow-ups and replies, folds width, case and spacing, and skips empty threads", () => {
  assert.deepEqual(recentThreads(threads, " ｇｐｕ 型号 "), [threads[0]]);
  assert.deepEqual(recentThreads(threads, "还有"), [threads[0]]);
  assert.deepEqual(recentThreads([...threads, { id: "empty", turns: [] }], ""), threads);
  assert.deepEqual(recentThreads(threads, "未知"), []);
});

const article = (id, title, age, extra = {}) => ({
  id,
  title,
  age,
  source: "日报",
  cat: "paper",
  summary: "",
  ...extra,
});
const articles = [
  article("other", "Chair design", 1),
  article("summary", "观察", 3, { summary: "量化性能" }),
  article("related", "更好的模型量化", 4, { source: "周刊" }),
  article("current", "端侧 AI 量化", 5),
  article("original", "研究", 8, { originalTitle: "AI Inference" }),
];

test("current article and bilingual headline matches rank first, then summaries and recency", () => {
  const results = relatedArticles(articles, "current");
  assert.deepEqual(
    results.map(({ article }) => article.id),
    ["current", "original", "related", "summary", "other"],
  );
  assert.equal(results.find(({ text }) => text.includes(searchKey(" Ｉnference "))).article.id, "original");
  assert.equal(results.find(({ text }) => text.includes("周刊")).article.id, "related");
  assert.equal(articles[0].id, "other");
});

test("missing reading context falls back to recency, excluding duplicate and empty IDs", () => {
  const results = relatedArticles([...articles, articles[1], article("", "空", 0)], "stale");
  assert.deepEqual(
    results.map(({ article }) => article.id),
    articles.map(({ id }) => id),
  );
});
