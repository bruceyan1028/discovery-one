import assert from "node:assert/strict";
import { after, test } from "node:test";
import { fileURLToPath } from "node:url";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { createServer } from "vite";

const vite = await createServer({
  root: fileURLToPath(new URL("../", import.meta.url)),
  configFile: false,
  server: { middlewareMode: true, hmr: false, ws: false, watch: null },
});
after(() => vite.close());
const { ModelCard } = await vite.ssrLoadModule("/src/components/SettingsBoard.tsx");
const { providers } = await vite.ssrLoadModule("/src/settings.ts");

test("each preset has an editable API address and displays the saved override", () => {
  for (const provider of providers) {
    const render = (current) => renderToStaticMarkup(createElement(ModelCard, { provider, current, busy: false }));
    const blank = render();
    assert.ok(blank.includes(provider.baseUrl));
    assert.doesNotMatch(blank, /<input[^>]*(readonly|disabled)/i);
    const current = { ...provider, base_url: "https://example.org/proxy/v1", label: "custom-id" };
    const saved = render(current);
    assert.ok(saved.includes(current.base_url));
    if (provider.baseUrl) assert.ok(!saved.includes(provider.baseUrl));
    else assert.match(blank, /placeholder="https:\/\/…\/v1"/);
    assert.doesNotMatch(saved, /<input[^>]*(readonly|disabled)/i);
    assert.match(saved, /留空保持不变/);
    assert.doesNotMatch(render({ ...current, requires_api_key: true }), /留空保持不变/);
  }
});
