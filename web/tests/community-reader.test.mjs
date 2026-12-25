import assert from "node:assert/strict";
import { after, test } from "node:test";
import { fileURLToPath } from "node:url";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { createServer } from "vite";

const vite = await createServer({
  root: fileURLToPath(new URL("../", import.meta.url)),
  configFile: false,
  server: { middlewareMode: true, hmr: false, ws: false, watch: null },
});
after(() => vite.close());
const { HnView } = await vite.ssrLoadModule("/src/components/reader/HnView.tsx");
const { NoteView } = await vite.ssrLoadModule("/src/components/reader/NoteView.tsx");
const { buildView } = await vite.ssrLoadModule("/src/readerContent.ts");
const { registerArticles } = await vite.ssrLoadModule("/src/library.ts");
const { loadReaderLang, saveReaderLang } = await vite.ssrLoadModule("/src/lib/readerLang.ts");

const hn = {
  ask: "Show HN: Project", titleZh: "分享我的项目", by: "Ada", when: "2026-12-24",
  points: "13 分", comments: "2 条评论", link: "https://example.org/Project",
  discussionUrl: "https://news.ycombinator.com/item?id=123", body: [], picks: [], ai: { points: [] },
};
const note = {
  titleZh: "笔记标题", author: "作者", ago: "2026-12-23", caption: "第一段\n第二段",
  tags: ["阅读"], images: ["https://example.org/1.jpg", "https://example.org/2.jpg"],
  likes: "0", saves: "", comments: "3", ai: { points: [] },
};
const render = (component, v, props) => renderToStaticMarkup(createElement(component, { v, ...props }));

test("HN submission and discussion remain distinct, including self posts", () => {
  const post = render(HnView, hn);
  for (const part of [hn.ask, hn.titleZh, hn.by, hn.link, hn.discussionUrl, hn.comments, hn.points]) assert.ok(post.includes(part));
  assert.doesNotMatch(post, /讨论摘录|AI 摘要/);
  const reply = { who: "Bob", ago: "2026-12-25", text: "I tried it." };
  const self = render(HnView, { ...hn, link: "", body: ["My question"], picks: [reply] }, { href: hn.discussionUrl });
  assert.doesNotMatch(self, /阅读原文/);
  assert.match(self, /My question.*讨论摘录.*Bob.*I tried it/);
  assert.doesNotMatch(render(HnView, { ...hn, link: "javascript:foo", discussionUrl: "data:text/html" }), /href=/);
});

test("HN defaults to original above Chinese by paragraph, including multi-paragraph comments", () => {
  const v = { ...hn, body: ["First", "Second", "First"], picks: [{ who: "bob", text: "Hi\n\nBye" }],
    translations: { First: "第一段", Second: "第二段", Hi: "你好", Bye: "再见" } };
  const paragraphs = (props) => Array.from(render(HnView, v, props).matchAll(/<span lang="([^"]+)">([^<]+)<\/span>/g),
    m => [m[1], m[2]]);
  const pairs = [[hn.ask, hn.titleZh], ["First", "第一段"], ["Second", "第二段"], ["First", "第一段"],
    ["Hi", "你好"], ["Bye", "再见"]];
  assert.deepEqual(paragraphs(), pairs.flatMap(([en, zh]) => [["en", en], ["zh-CN", zh]]));
  assert.deepEqual(paragraphs({ lang: "zh" }), pairs.map(([, zh]) => ["zh-CN", zh]));
  assert.deepEqual(paragraphs({ lang: "orig" }), pairs.map(([en]) => ["en", en]));
});

test("missing and echoed translations preserve original paragraphs without duplicate text", () => {
  const v = { ...hn, titleZh: "", body: ["Already English", "Missing", "中文原段落"],
    translations: { [hn.ask]: "我的项目", "Already English": "Already English" } };
  const partial = render(HnView, v, { lang: "zh" });
  assert.match(partial, /我的项目.*Already English.*Missing.*中文原段落/);
  assert.doesNotMatch(partial, /Show HN/);
  assert.equal(render(HnView, v).split("Already English").length, 2);
  assert.match(render(HnView, { ...hn, canTranslate: true, body: ["Visible"] }), /正在翻译.*Visible/);
  assert.doesNotMatch(render(HnView, { ...hn, canTranslate: true }, { lang: "orig" }), /正在翻译/);
});

test("HN has a separate reading preference even when normal articles use translation only", (t) => {
  const storage = new Map();
  const previous = Object.getOwnPropertyDescriptor(globalThis, "localStorage");
  Object.defineProperty(globalThis, "localStorage", { configurable: true,
    value: { getItem: key => storage.get(key), setItem: (key, value) => storage.set(key, value) } });
  t.after(() => {
    if (previous) Object.defineProperty(globalThis, "localStorage", previous);
    else delete globalThis.localStorage;
  });
  saveReaderLang("zh");
  assert.equal(loadReaderLang("both", "hn"), "both");
  saveReaderLang("orig", "hn");
  assert.equal(loadReaderLang("both", "hn"), "orig");
  assert.equal(loadReaderLang(), "zh");
});

test("note shows the actual caption, accessible gallery, author and available metrics", () => {
  const html = render(NoteView, note);
  assert.match(html, /作者.*笔记标题.*下一张图片.*第一段\n第二段.*#阅读/);
  assert.match(html, /<b>0<\/b> 赞/);
  assert.doesNotMatch(html, /收藏|<video|AI 摘要/);
  assert.match(render(NoteView, note, { loading: true }), /正在加载笔记/);
  assert.match(render(NoteView, note, { unavailable: true }), /暂时无法加载完整笔记/);
});

test("only a playable URL creates a real video control", () => {
  const href = "https://www.xiaohongshu.com/explore/0123456789abcdef01234567";
  const video = { src: "https://example.org/n.mp4", poster: note.images[0], duration: 8 };
  const playable = render(NoteView, { ...note, video }, { href });
  assert.match(playable, /<video[^>]*controls[^>]*playsInline/i);
  assert.ok(playable.includes(video.src));
  const fallback = render(NoteView, { ...note, video: { ...video, src: undefined } }, { href });
  assert.match(fallback, /前往小红书观看/);
  assert.doesNotMatch(fallback, /<video/);
});

test("live IDs cannot select demo authors, media, translations or engagement", () => {
  const first = { id: "h1", cat: "hn", title: "Real title", source: "Hacker News", summary: "", age: 2 };
  const second = { ...first, id: "s1", cat: "xhs", source: "小红书 · 本人", title: "新帖" };
  registerArticles([first, second]);
  const story = buildView(first);
  assert.equal(story.titleZh, first.title);
  assert.equal(story.by + story.points + story.comments, "");
  assert.deepEqual(story.picks, []);
  const post = buildView(second);
  assert.equal(post.author, "本人");
  assert.equal(post.titleZh, "新帖");
  assert.deepEqual(post.images, []);
  assert.equal(post.likes + post.saves, "");
});
