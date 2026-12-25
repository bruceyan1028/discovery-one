import assert from "node:assert/strict";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { runnerImport } from "vite";
const { module: { completeFeeds, loadSnapshot, toArticles } } =
  await runnerImport(fileURLToPath(new URL("../src/data/snapshot.ts", import.meta.url)), { configFile: false });
const { module: { channelArticles } } =
  await runnerImport(fileURLToPath(new URL("../src/channels.ts", import.meta.url)), { configFile: false });

test("the channel keeps the archive order across platform files, partial loads and equal ages", () => {
  const a = { id: "a", cat: "article", age: 12.4 };
  const b = { id: "b", cat: "wechat", age: 12.4 };
  const channel = { items: ["b", "a"] };
  assert.deepEqual(channelArticles(channel, [a]), [a]);
  assert.deepEqual(channelArticles(channel, [a, b]), [b, a]);
  assert.deepEqual(channelArticles(channel, [b, a]), [b, a]);
});

const core = {
  schema: "discovery-one.snapshot", partial: true, sources: { groups: [] }, daily: {},
  counts: { signals: 2 }, articles: [{ id: "a", title: "Alpha" }],
  channels: [{ id: "agents", items: ["b", "a"] }],
};

test("split feeds publish a complete archive, deduplicate cards and keep shared items on their platform", async (t) => {
  const before = globalThis.location;
  globalThis.location = new URL("https://example.github.io/project/");
  t.after(() => {
    if (before === undefined) delete globalThis.location;
    else globalThis.location = before;
  });
  t.mock.method(globalThis, "fetch", async (url) => {
    assert.ok(url.startsWith("/api/workbench/data/"));
    if (url.endsWith("discovery-one.json")) return Response.json(core);
    if (url.endsWith("/article.json")) return Response.json(core.articles);
    if (url.endsWith("/wechat.json")) return Response.json([{ id: "b", title: "Beta", channelOnly: true }]);
    return Response.json([]);
  });
  const snapshot = await completeFeeds(await loadSnapshot());
  assert.equal(snapshot.partial, false);
  assert.deepEqual(toArticles(snapshot).map(a => [a.id, a.channelOnly]), [["a", undefined], ["b", true]]);
  assert.deepEqual(snapshot.channels[0].items, ["b", "a"]);
});

test("a missing platform file or unresolved channel ID cannot replace the last good feed", async (t) => {
  t.mock.method(globalThis, "fetch", async () => new Response("", { status: 503 }));
  assert.equal(await completeFeeds(core), null);
  assert.equal(await completeFeeds({ ...core, counts: { signals: 1 } }), null);
  const full = { ...core, partial: false };
  assert.equal(await completeFeeds(full), full);
});

test("a cold load keeps valid sections and retries an inconsistent split archive", async (t) => {
  const snap = { ...core, counts: { signals: 3 }, feedCounts: { article: 2, wechat: 1 } };
  let down = true;
  t.mock.method(globalThis, "fetch", async (url) => {
    if (url.endsWith("/article.json")) return Response.json([{ id: "a", cat: "article" }, { id: "c", cat: "article" }]);
    if (url.endsWith("/wechat.json")) return down ? new Response("", { status: 503 }) :
      Response.json([{ id: "b", cat: "wechat" }]);
    return Response.json([]);
  });
  let partial;
  assert.equal(await completeFeeds(snap, (s) => { partial = s; }), null);
  assert.equal(partial.partial, true);
  assert.deepEqual(partial.articles.map(a => a.id), ["a", "c"]);
  down = false;
  const complete = await completeFeeds(snap);
  assert.equal(complete.partial, false);
  assert.deepEqual(complete.articles.map(a => a.id).sort(), ["a", "b", "c"]);
});
