import assert from "node:assert/strict";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { runnerImport } from "vite";

const { module: { hardwareList, indicators } } = await runnerImport(
  fileURLToPath(new URL("../src/lib/hardware.ts", import.meta.url)),
  { configFile: false },
);

test("catalog price checks, delivery updates and undated campaigns cannot become launches", () => {
  const data = [
    { id: "catalog", verifiedAt: "2026-12-24", publishedAt: "2026-12-23" },
    { id: "campaign", marketEvent: true, heatRank: 2 },
    { id: "article", marketEvent: true, publishedAt: "2026-12-18T11:11:00+09:00" },
    { id: "event", marketEvent: true, heatRank: 1, publishedAt: "2026-12-17T20:11:00-08:00" },
    { id: "delivery", marketEvent: true, heatRank: 3, publishedAt: "2026-12-19", releaseStatus: "交付动态" },
    { id: "missing", marketEvent: true, publishedAt: "?" },
  ];
  const ids = view => hardwareList(data, view).map(item => item.id);
  assert.deepEqual(ids("latest"), ["event", "article"]);
  assert.deepEqual(ids("hot"), ["event", "campaign", "delivery"]);
  assert.deepEqual(ids("catalog"), ["catalog"]);
  assert.equal(data[0].id, "catalog");
});

test("an observed zero is different from unavailable engagement", () => {
  assert.deepEqual(indicators({ comments: 0 }), ["0 条评论"]);
  assert.deepEqual(indicators({ votes: 54, comments: 9 }), ["54 票", "9 条评论"]);
  assert.deepEqual(indicators({ backers: 892 }), ["892 人支持"]);
  assert.deepEqual(indicators({}), []);
});
