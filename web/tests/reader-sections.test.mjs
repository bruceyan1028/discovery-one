import assert from "node:assert/strict";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { runnerImport } from "vite";

const path = fileURLToPath(new URL("../src/readerContent.ts", import.meta.url));
const { module: { essaySections } } = await runnerImport(path, { configFile: false });
const section = { t: "h", id: "body-3", num: "03", title: "02" };
const subtitle = { t: "p", text: "Results", text_zh: "结果", inlines: [{ text: "Results", bold: true }] };
const source = { blocks: [section, subtitle], toc: [{ id: "body-3", num: "03", label: "02" }] };

test("the original chapter number and bold caption share a stable anchor and translation", () => {
  const result = essaySections(source);
  assert.deepEqual(result.toc, [{ id: "body-3", num: "02", label: "结果" }]);
  assert.deepEqual(result.blocks, [{ ...section, num: "02", title: "Results", title_zh: "结果" }]);
  assert.equal(source.blocks.length, 2);
  assert.equal(section.title, "02");
  const intro = { t: "h", id: "body-1", num: "01", title: "原文" };
  const withIntro = essaySections({
    blocks: [intro, ...source.blocks],
    toc: [{ id: intro.id, num: "01", label: intro.title }, ...source.toc],
  });
  assert.deepEqual(withIntro.toc.map((t) => t.num), ["", "02"]);
  assert.equal(withIntro.blocks[0].num, "");
});

test("a number alone needs no second number and never consumes a normal paragraph or link", () => {
  for (const next of [
    { t: "p", text: "正文" },
    { ...subtitle, inlines: [{ text: "Results", bold: true, href: "https://example.org" }] },
    { ...subtitle, inlines: [{ text: "R", bold: true }] },
    { t: "img", src: "/cover.jpg" },
  ]) {
    const view = essaySections({ ...source, blocks: [section, next] });
    assert.deepEqual(view.toc, [{ id: "body-3", num: "", label: "02" }]);
    assert.deepEqual(view.blocks, [{ ...section, num: "" }, next]);
  }
});
