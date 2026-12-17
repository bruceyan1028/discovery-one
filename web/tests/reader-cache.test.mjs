// Run from web with node --test tests/reader-cache.test.mjs
import assert from "node:assert/strict";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { runnerImport } from "vite";

const path = fileURLToPath(new URL("../src/library.ts", import.meta.url));
const { module: reader } = await runnerImport(path, { configFile: false });
const paragraph = (n) => ({ t: "p", text: "文".repeat(n) });
const heading = (id, title) => ({ t: "h", id, title, num: "01" });
const essay = (blocks, note = "") => ({ kind: "essay", readerRev: 5, toc: [], blocks, note });
const saved = { ...essay([paragraph(1200)]), readerRev: 4 };
const summary = essay([paragraph(1500)], "当前仅展示摘要，点击「原文」可阅读全文。");
const text = essay([paragraph(1300)], "当前为采集到的文字版，部分图文排版可能缺失。");
const full = essay([heading("body-1", "原文"), paragraph(1300)]);

test("an existing article survives incomplete replacements", () => {
  const rejected = {
    summary,
    cover: essay([{ t: "img", src: "/cover.jpg" }]),
    translation: essay([paragraph(1500)], "当前仅有中文译文，原文请到来源网站查看。"),
    commentary: essay([heading("analysis", "AI 解读"), paragraph(1500)]),
    inflated: essay([
      heading("analysis", "AI 解读"), paragraph(1500),
      heading("body-1", "原文"), paragraph(50),
      heading("body-2", "未对齐的译文"), paragraph(1500),
    ]),
    truncated: essay([{ ...paragraph(800), truncated: true }]),
    partial: essay([paragraph(800)], "正文可能不完整，点击「原文」可阅读全文。"),
    shortened: essay([paragraph(50)]),
  };
  for (const [name, view] of Object.entries(rejected)) {
    assert.equal(reader.currentEssay(view, saved), false, name);
  }
});

test("an empty or summary-only view can upgrade, including to a short structured article", () => {
  assert.equal(reader.currentEssay(full, essay([])), true);
  assert.equal(reader.currentEssay(essay([{ t: "list", items: ["步骤"] }]), summary), true);
  assert.equal(reader.currentEssay(text, saved), true);
  assert.equal(reader.currentEssay(saved, full), false);
});

test("a failed refresh, a source snapshot and a text fallback retry on open after ten minutes", (t) => {
  let now = 1000;
  t.mock.method(Date, "now", () => now);
  const id = "story";
  for (const result of [undefined, { ...full, readerSource: "snapshot" }, text]) {
    reader.registerViews([{ id, view: saved }]);
    assert.equal(reader.needsViewCheck(id, true), true);
    reader.registerView(id, result);
    assert.equal(reader.liveView(id), result ?? saved);
    assert.equal(reader.needsViewCheck(id, true), false);
    now += 599_999;
    assert.equal(reader.needsViewCheck(id, true), false);
    now += 1;
    assert.equal(reader.needsViewCheck(id, true), true);
    assert.equal(reader.needsViewCheck(id, false), false);
    reader.registerView(id, full);
    now += 600_000;
    assert.equal(reader.needsViewCheck(id, true), false);
  }
});
