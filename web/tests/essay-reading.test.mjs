import assert from "node:assert/strict";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { runnerImport } from "vite";

const lib = (file) => runnerImport(fileURLToPath(new URL("../src/lib/" + file, import.meta.url)), { configFile: false });
const { module: { essayReading } } = await lib("essayReading.ts");
const { module: { loadReaderLang } } = await lib("readerLang.ts");

const essay = (blocks) => ({ kind: "essay", blocks, toc: [] });
const h = (id, title, title_zh = "") => ({ t: "h", id, title, title_zh, num: "01" });
const p = (text, text_zh = "") => ({ t: "p", text, text_zh });
const cover = { t: "img", src: "/cover.jpg" };
const fig = { t: "img", src: "/diagram.jpg", caption: "Fig 1" };
const video = { t: "video", provider: "file", src: "/clip.mp4" };
const table = { t: "table", head: ["x"], rows: [["0"]] };
const commentary = [h("analysis", "AI 解读"), p("开头分析"), h("sec01", "Data", "数据"), p("解读内容")];
const body = h("body-1", "原文");
const overview = (blocks) => blocks.map((b) => b.src || b.title_zh || b.title || b.text || b.t);

test("publisher section numbers survive removal of the synthetic heading", () => {
  const section = { ...h("body-2", "Findings", "结论"), num: "07" };
  const saved = essay([{ ...body, num: "" }, section, p("Paragraph", "正文")]);
  const result = essayReading(saved, "zh").view;
  assert.equal(result.blocks[0].num, "07");
  assert.deepEqual(result.toc, [{ id: "body-2", label: "结论", num: "07" }]);
});

test("paired prose stays in its source layout with a language-specific index", () => {
  const blocks = [p("First", "甲"), fig, h("body-2", "Data", "数据"), p("Second", "乙"), table, video];
  const saved = essay([...commentary, h("body-1", "双语正文"), ...blocks]);
  const snapshot = structuredClone(saved);
  for (const lang of ["zh", "orig", "both"]) {
    const result = essayReading(saved, lang);
    assert.equal(result.alternate, "译文");
    assert.equal(result.commentary.length, 3);
    assert.deepEqual(result.view.blocks, blocks);
    assert.deepEqual(result.view.toc.map(({ label }) => label), [lang === "orig" ? "Data" : "数据"]);
  }
  assert.deepEqual(snapshot, saved);
  assert.equal(loadReaderLang("zh"), "zh");
});

test("legacy full translations preserve leading, consecutive and trailing media without an original appendix", () => {
  const source = [cover, body, p("Alpha"), fig, table, p("Beta"), video];
  const saved = essay([...source, h("body-2", "中文译文"), p("甲"), p("乙"), h("body-3", "随文媒体")]);
  assert.deepEqual(essayReading(saved, "zh").view.blocks, [cover, p("甲"), fig, table, p("乙"), video]);
  assert.deepEqual(essayReading(saved, "orig").view.blocks, source.filter((b) => b !== body));
  assert.deepEqual(essayReading(saved, "both").view.blocks, [cover, p("甲"), p("Alpha"), fig, table, p("乙"), p("Beta"), video]);
  const single = essay([h("body-1", "中文译文"), p("只有译文"), h("body-2", "随文媒体"), fig]);
  assert.deepEqual(essayReading(single, "orig").view.blocks, [p("只有译文"), fig]);
  assert.equal(essayReading(single, "orig").alternate, undefined);
});

test("commentary stays distinct from translation and projects ordered figures at matching sections", () => {
  const source = [cover, body, p("First"), fig, h("body-2", "Data"), video, p("Second"), table, p("Third")];
  const saved = essay([...commentary, ...source]);
  const result = essayReading(saved, "zh");
  assert.equal(result.alternate, "AI 解读");
  assert.deepEqual(overview(result.view.blocks), [cover.src, "开头分析", fig.src, "数据", video.src, "解读内容", "table"]);
  assert.deepEqual(overview(essayReading(saved, "orig").view.blocks), [cover.src, "First", fig.src, "Data", video.src, "Second", "table", "Third"]);
  const both = essayReading(saved, "both").view;
  assert.deepEqual(both.blocks.filter((b) => ["img", "video", "table"].includes(b.t)), [cover, fig, video, table]);
  assert.deepEqual(both.toc.map((t) => t.id), ["sec01"]);
});

test("Chinese source, commentary-only records and partially aligned text lose no content", () => {
  const cn = essay([...commentary, body, p("中文原文"), fig]);
  assert.equal(essayReading(cn, "zh").alternate, undefined);
  assert.deepEqual(essayReading(cn, "zh").view.blocks, [p("中文原文"), fig]);
  assert.deepEqual(essayReading(essay(commentary), "zh").view.blocks, commentary);
  const paired = p("First", "首段");
  const partial = essay([body, paired, table, p("Repeated"), fig, p("Repeated"), h("body-3", "未对齐的译文"), p("甲"), p("乙")]);
  assert.deepEqual(essayReading(partial, "zh").view.blocks, [paired, table, p("甲"), fig, p("乙")]);
  assert.deepEqual(essayReading(partial, "orig").view.blocks, [paired, table, p("Repeated"), fig, p("Repeated")]);
});
