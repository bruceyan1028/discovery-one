import assert from "node:assert/strict";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { runnerImport } from "vite";

const lib = (file) => runnerImport(fileURLToPath(new URL("../src/lib/" + file, import.meta.url)), { configFile: false });
const { module: { loadBoard, nextBoard } } = await lib("boardData.ts");
const { module: { normalizeMarket, quoteTime, TENCENT_SYMBOLS } } = await lib("tencent.ts");

test("the public workbench route loads independently of an account API", async (t) => {
  const data = { leaderboard: { models: [{ name: "Fresh" }] } };
  const calls = [];
  t.mock.method(globalThis, "fetch", async (path, options) => {
    calls.push(path);
    assert.equal(options.cache, "no-cache");
    return Response.json(data, { headers: { "X-Board-Source": "collection" } });
  });
  const result = await loadBoard("dashboard", new AbortController().signal);
  assert.deepEqual(calls, ["/data/live-boards/dashboard.json"]);
  assert.deepEqual(result, { data, origin: "collection" });
});

test("an HTML fallback, 401 or missing static file never hides an available snapshot", async (t) => {
  const data = { products: [{ name: "Reader", imageSrc: "./data/boards/media/reader.png" }] };
  const calls = [];
  t.mock.method(globalThis, "fetch", async (url) => {
    calls.push(url);
    if (url.startsWith("/api/")) return new Response("", { status: 401 });
    if (url === "./data/boards/products.json") return new Response("<html>");
    if (url === "../data/boards/products.json") return Response.json(data);
    return Response.json({ error: "missing" });
  });
  const result = await loadBoard("software", new AbortController().signal);
  assert.deepEqual(result, { data, origin: "snapshot" });
  assert.equal(calls.length, 4);
});

test("cancelled loads stop before reaching another endpoint", async (t) => {
  const controller = new AbortController();
  const mock = t.mock.method(globalThis, "fetch", async () => {
    controller.abort();
    throw controller.signal.reason;
  });
  await assert.rejects(loadBoard("industry", controller.signal), { name: "AbortError" });
  assert.equal(mock.mock.callCount(), 1);
});

test("failed polls retain the last good result and allow a later update", () => {
  const live = { data: { generatedAt: "2026-12-22" }, origin: "collection" };
  const fallback = { data: { generatedAt: "2026-12-15" }, origin: "snapshot" };
  const resumed = { data: { generatedAt: "2026-12-23" }, origin: "collection" };
  assert.deepEqual(nextBoard({ data: null }, fallback), fallback);
  for (const failed of [undefined, fallback]) {
    const kept = nextBoard(live, failed);
    assert.deepEqual(kept.data, live.data);
    assert.ok(kept.error);
    assert.deepEqual(nextBoard(kept, resumed), resumed);
  }
});

test("logos and prices follow ticker symbols across old, unordered and incomplete payloads", () => {
  const row = (code, price) => ({ code, price, name: "old name", pct: 1, logo: "", points: [1, 2, 3] });
  const result = normalizeMarket("us", { stocks: [row("usAVGO", 400), row("usANT", 200), row("usNVDA", 100)] });
  assert.deepEqual(result.stocks.map((s) => [s.name, s.price]), [["英伟达", 100], ["Anthropic", 200]]);
  assert.equal(result.stocks[1].logo, "logos/anthropic.svg");
  assert.throws(() => normalizeMarket("cn", { stocks: [row("sh688111", 60)] }));
  assert.equal(normalizeMarket("cn", { stocks: [row("sh688836", 30)] }).stocks[0].name, "宇树科技");
  const all = Object.values(TENCENT_SYMBOLS).flat();
  assert.equal(new Set(all.map((s) => s.code)).size, 24);
  assert.ok(all.every((s) => s.logo.startsWith("logos/")));
  assert.equal(quoteTime("20261223150000"), "2026-12-23 15:00");
  assert.equal(quoteTime("2026/12/22 16:00:00"), "2026-12-22 16:00");
});
