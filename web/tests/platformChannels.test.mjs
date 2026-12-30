import assert from "node:assert/strict";
import { after, test } from "node:test";
import { fileURLToPath } from "node:url";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { createServer } from "vite";

// the reading edition is selected by `--mode pages`; render the board in that
// mode to check the Pages-only platform channel layout
const vite = await createServer({
  root: fileURLToPath(new URL("../", import.meta.url)),
  configFile: false,
  mode: "pages",
  server: { middlewareMode: true, hmr: false, ws: false, watch: null },
});
after(() => vite.close());
const { PushBoard } = await vite.ssrLoadModule("/src/components/PushBoard.tsx");
const { managedChannels } = await vite.ssrLoadModule("/src/push.ts");

test("the three platform channels carry their complete configuration fields", () => {
  const ids = managedChannels.map((ch) => ch.id);
  assert.deepEqual(ids, ["feishu", "dingtalk", "wecom"]);
  const labels = Object.fromEntries(managedChannels.map((ch) => [ch.id, ch.fields.map((f) => f.label)]));
  assert.deepEqual(labels.feishu, ["App ID", "App Secret", "群 chat_id"]);
  assert.deepEqual(labels.dingtalk, ["Webhook", "加签密钥"]);
  assert.deepEqual(labels.wecom, ["Webhook"]);
  assert.ok(managedChannels[0].fields.some((f) => f.secret), "App Secret stays masked");
  assert.ok(managedChannels.every((ch) => ch.kind && ch.desc));
});

test("the Pages reading edition shows every platform channel configuration item", () => {
  const html = renderToStaticMarkup(
    createElement(PushBoard, { snap: null, focusMcp: false, onMcpFocus: () => {} }),
  );
  for (const text of ["飞书", "钉钉", "企业微信", "自建应用机器人", "群机器人"]) {
    assert.ok(html.includes(text), `missing ${text}`);
  }
  for (const label of ["App ID", "App Secret", "群 chat_id", "Webhook", "加签密钥"]) {
    assert.ok(html.includes(label), `missing field ${label}`);
  }
  assert.ok(html.includes("未配置"), "empty configuration values are still listed");
  assert.ok(html.includes("完整配置项"), "the section states the full configuration is shown");
});
