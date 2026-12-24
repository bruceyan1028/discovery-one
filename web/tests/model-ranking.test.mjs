import assert from "node:assert/strict";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { runnerImport } from "vite";

const { module: { rankModels } } = await runnerImport(
  fileURLToPath(new URL("../src/lib/modelRanking.ts", import.meta.url)),
  { configFile: false },
);

test("a missing measurement keeps the model and link but never takes a rank", () => {
  const models = [
    { name: "Early", url: "/early", speed: null, price: 0.525 },
    { name: "Later", speed: 12, price: 0 },
    { name: "Unknown", speed: NaN },
    { name: "Fast", speed: 24, price: 1 },
  ];
  const rows = rankModels(models, "speed", true);
  assert.deepEqual(rows.map(({ model, rank }) => [model.name, rank]), [
    ["Fast", 1], ["Later", 2], ["Early", null], ["Unknown", null],
  ]);
  assert.equal(rows[2].model.url, "/early");
  assert.equal(rows[3].value, null);
  assert.deepEqual(rankModels(models, "price", true).map((r) => r.value), [0, 0.525, 1, null]);
  assert.equal(models[0].name, "Early");
});

test("new values re-enter the ranking and category order remains stable", () => {
  const models = [{ latency: 3 }, { latency: null }, { latency: 1 }];
  assert.deepEqual(rankModels(models, "latency", true).map((r) => r.value), [1, 3, null]);
  assert.deepEqual(rankModels(models, "latency", false).map((r) => r.value), [3, 1, null]);
  models[1].latency = 0.95;
  assert.equal(rankModels(models, "latency", true)[0].model, models[1]);
  assert.deepEqual(rankModels(models, "coding", true).map((r) => r.rank), [null, null, null]);
});
