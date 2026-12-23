import assert from "node:assert/strict";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { runnerImport } from "vite";

const lib = (file) => runnerImport(fileURLToPath(new URL("../src/lib/" + file, import.meta.url)), { configFile: false });
const { module: { loadBoard, nextBoard } } = await lib("boardData.ts");
const { module: { mergeMarket, normalizeMarket, quoteTime, snapshotLabel, TENCENT_SYMBOLS } } = await lib("tencent.ts");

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

test("GitHub Pages reads the repository's board files without probing the account site", async (t) => {
  const data = { products: [{ name: "Headset" }] };
  const before = globalThis.location;
  globalThis.location = new URL("https://example.github.io/project/");
  t.after(() => {
    if (before === undefined) delete globalThis.location;
    else globalThis.location = before;
  });
  const calls = [];
  t.mock.method(globalThis, "fetch", async (url) => {
    calls.push(url);
    return Response.json(data);
  });
  const result = await loadBoard("hardware", new AbortController().signal);
  assert.deepEqual(calls, ["./data/boards/hardware.json"]);
  assert.deepEqual(result, { data, origin: "snapshot" });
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
  assert.deepEqual(result.stocks.map((s) => [s.name, s.price]), [["NVIDIA", 100], ["Anthropic", 200]]);
  assert.equal(result.stocks[1].logo, "logos/anthropic.svg");
  assert.throws(() => normalizeMarket("cn", { stocks: [row("sh688111", 60)] }));
  assert.equal(normalizeMarket("cn", { stocks: [row("sh688836", 30)] }).stocks[0].name, "宇树科技");
  assert.ok(TENCENT_SYMBOLS.us.every(({ name }) => /^[a-zA-Z .&-]+$/.test(name)));
  const all = Object.values(TENCENT_SYMBOLS).flat();
  assert.equal(new Set(all.map((s) => s.code)).size, 24);
  assert.ok(all.every((s) => s.logo.startsWith("logos/")));
  assert.equal(quoteTime("20261223150000"), "2026-12-23 15:00");
  assert.equal(quoteTime("2026/12/22 16:00:00"), "2026-12-22 16:00");
});

test("a live price update without chart data preserves the right ticker and its real timestamp", () => {
  const packet = (stocks, updated_at) => normalizeMarket("us", { stocks, updated_at });
  const row = (code, price, points = []) => ({ code, price, points, pct: 1 });
  const baked = packet([row("usANT", 70, [1, 4, 5]), row("usNVDA", 90, [2, 3, 6])], "20261222160000");
  const live = packet([row("usANT", 79)], "20261223094000");
  const next = mergeMarket(live, baked);
  const ant = next.stocks.find((q) => q.code === "usANT");
  assert.equal(ant.price, 79);
  assert.deepEqual(ant.points, [1, 4, 5]);
  assert.deepEqual(snapshotLabel(ant), { text: "走势 12-22", title: "走势快照 · 2026-12-22 16:00" });
  assert.equal(snapshotLabel(next.stocks.find((q) => q.code === "usNVDA")).text, "行情 12-22");
  assert.deepEqual(live.stocks[0].points, []);
  const later = mergeMarket(packet([row("usANT", 80, [2])], "20261223095500"), next);
  assert.equal(later.stocks[0].trend_snapshot_at, "20261222160000");
  const fresh = mergeMarket(packet([row("usANT", 81, [8, 9, 10])], "20261223101000"), later);
  assert.deepEqual(fresh.stocks[0].points, [8, 9, 10]);
  assert.equal(snapshotLabel(fresh.stocks[0]), undefined);
});
