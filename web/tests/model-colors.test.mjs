import assert from "node:assert/strict";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { runnerImport } from "vite";

const { module: { modelColors } } = await runnerImport(
  fileURLToPath(new URL("../src/lib/modelColors.ts", import.meta.url)),
  { configFile: false },
);

test("publisher colors are shared across AA and HF but distinct for related repositories", () => {
  const publishers = ["Thinking Machines", "RMDWLLC", "Kimi", "Qwen", "OpenBMB", "AllenAI", "InternLM"];
  const color = modelColors(publishers);
  assert.equal(color("Thinking Machines"), color("thinkingmachines"));
  assert.equal(color("RMDWLLC"), color(" rmdwllc "));
  assert.equal(color("Kimi"), color("moonshotai"));
  assert.equal(color("Qwen"), color("Alibaba"));
  assert.equal(color("Meta"), color("meta-models"));
  assert.equal(new Set(publishers.map(color)).size, publishers.length);
  assert.notEqual(color("thinkingmachines"), color("RMDWLLC"));
});

test("new organizations cannot collide, even with identical string hashes", () => {
  const owners = ["a~", "b_", "az", "b[", ...Array.from({ length: 200 }, (_, i) => `lab-${i}`)];
  const first = modelColors(owners);
  const reordered = modelColors([...owners].reverse().concat(owners));
  assert.deepEqual(owners.map(first), owners.map(reordered));
  assert.equal(new Set(owners.map(first)).size, owners.length);
  assert.deepEqual(owners.slice(5, 11).map(first), owners.map(first).slice(5, 11));
});
