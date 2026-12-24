import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

function variables(path) {
  const css = readFileSync(new URL("../src/" + path, import.meta.url), "utf8");
  return new Set(Array.from(css.matchAll(/(--[\w-]+)\s*:/g), (match) => match[1]));
}

test("dashboard styles inherit shared light and dark tokens without shadowing them", () => {
  const shared = variables("styles/tokens.css");
  assert.ok(shared.has("--reader") && shared.has("--card"));
  for (const name of ["InsightsBoard.module.css", "ProductionBoard.css", "ProductsPage.css"]) {
    const local = variables("components/" + name);
    assert.deepEqual([...local].filter((key) => shared.has(key)), [], name);
  }
});
