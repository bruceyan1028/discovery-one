import assert from "node:assert/strict";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { runnerImport } from "vite";

const path = fileURLToPath(new URL("../src/lib/harness.ts", import.meta.url));
const { module: harness } = await runnerImport(path, { configFile: false });

function stream(...events) {
  const bytes = new TextEncoder().encode(
    events.map((e) => "data: " + JSON.stringify(e) + "\r\n\r\n").join(""),
  );
  return new ReadableStream({
    start(controller) {
      for (const b of bytes) controller.enqueue(Uint8Array.of(b));
      controller.close();
    },
  });
}

test("split UTF-8 and the final verified answer", async () => {
  const progress = [];
  const delta = { type: "delta", text: "参考[9]" };
  const result = await harness.readAnswer(
    stream(delta, { type: "done", answer: "参考〔来源未核实〕" }),
    (e) => progress.push(e),
  );
  assert.deepEqual(progress, [delta]);
  assert.equal(result.answer, "参考〔来源未核实〕");
});

test("only valid trace IDs from the final answer are displayed and never sent in history", async () => {
  const id = "21d7fc2c-3e77-4a2f-bc3f-273b1f3b4519";
  const read = (trace_id) =>
    harness.readAnswer(
      stream({ type: "delta", text: "答", trace_id: id }, { type: "done", answer: "答", trace_id }),
      () => {},
    );
  const answer = await read(id);
  assert.equal(answer.trace_id, id);
  assert.deepEqual(harness.historyFor([{ question: "问", ...answer }], "chat"), [
    { question: "问", answer: "答", sources: {} },
  ]);
  for (const invalid of [undefined, null, [id], "bad", id + "<script>", "0".repeat(36)]) {
    assert.equal((await read(invalid)).trace_id, undefined);
  }
});

test("neither an incomplete stream nor an error completes a turn", async () => {
  await assert.rejects(
    harness.readAnswer(stream({ type: "delta", text: "部分" }), () => {}),
    /中断/,
  );
  await assert.rejects(
    harness.readAnswer(stream({ type: "error", message: "未完成" }), () => {}),
    /未完成/,
  );
});

test("bounded history sends record identifiers without URLs or article text", () => {
  const turns = Array.from({ length: 18 }, (_, i) => ({
    question: String(i),
    answer: "答".repeat(2100),
    research: { sources: [{ id: 2, recordId: "s", url: "https://example.org" }] },
  }));
  const history = harness.historyFor(turns, "research");
  assert.equal(harness.historyFor(turns, "chat").length, 12);
  assert.equal(history.length, 4);
  assert.deepEqual(history[0], { question: "14", answer: "答".repeat(2000), sources: { 2: "s" } });
});

test("focusing a different source keeps the question and replaces only the shortcut", () => {
  const draft = harness.focusDraft("门票多少钱？", 1);
  assert.equal(harness.focusDraft(draft, 2), "仅根据 [2] 回答，门票多少钱？");
  assert.equal(harness.emptyDraft(draft), false);
  assert.equal(harness.emptyDraft(harness.focusDraft("", 2)), true);
  assert.equal(harness.emptyDraft("  "), true);
});
