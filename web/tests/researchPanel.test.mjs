import assert from "node:assert/strict";
import { after, test } from "node:test";
import { fileURLToPath } from "node:url";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { createServer } from "vite";

const vite = await createServer({
  root: fileURLToPath(new URL("../", import.meta.url)),
  configFile: false,
  server: { middlewareMode: true, hmr: false, watch: null },
});
after(() => vite.close());
const { ResearchPanel } = await vite.ssrLoadModule("/src/components/ResearchPanel.tsx");
const { Result, ResearchPath } = await vite.ssrLoadModule("/src/components/ResearchResult.tsx");
const { default: articleList } = await vite.ssrLoadModule("/src/components/ArticleList.module.css");
const { default: workbench } = await vite.ssrLoadModule("/src/components/DiscoveryOneApp.module.css");
const { NAV } = await vite.ssrLoadModule("/src/content.ts");

test("AI navigation is app-only and leaves every other row reachable", () => {
  assert.ok(NAV.find((row) => row.id === "ai" && row.appOnly));
  assert.deepEqual(NAV.slice(-3).map((row) => row.id), ["push", "ai", "settings"]);
  for (const positions of [
    NAV.map((row) => row.appY?.open ?? row.yOpen),
    NAV.map((row) => row.appY?.rail ?? row.yRail),
  ]) {
    for (let i = 1; i < positions.length; i++) assert.ok(positions[i] - positions[i - 1] >= 40);
  }
});

test("authenticated panel never shows another user’s history before identity and model checks", () => {
  globalThis.location = { hostname: "example.github.io" };
  Object.defineProperty(globalThis, "localStorage", {
    value: {
      getItem(key) {
        if (key === "discovery-one.local-search.v1")
          return JSON.stringify([{ id: "recent", turns: [{ question: "本地的历史问题", answer: "摘要" }] }]);
        return JSON.stringify([{ id: "private", turns: [{ question: "模型历史问题", answer: "回答" }] }]);
      },
    },
    configurable: true,
  });
  const panel = (view, small = false, current) => {
    globalThis.matchMedia = () => ({ matches: small });
    return renderToStaticMarkup(
      createElement(ResearchPanel, { view, current, articles: [], demo: false, navigate: () => {} }),
    );
  };
  const page = panel("page");
  assert.ok(page.includes(articleList.col), "history uses the native article list");
  assert.ok(page.includes(workbench.emptyReader), "chat uses the native reader surface");
  assert.match(page, /<h2>对话历史<\/h2>/);
  assert.doesNotMatch(page, /建议问题|快捷提问|还没有对话|Discovery One Agent/);
  for (const text of [
    "今天想研究什么？",
    "搜索历史",
    "Copilot",
    "返回工作台",
  ])
    assert.ok(page.includes(text), text);
  assert.doesNotMatch(page, /本地的历史问题|模型历史问题|LangGraph|LangSmith/);
  const phone = panel("page", true);
  assert.doesNotMatch(phone, /本地的历史问题/);
  assert.match(phone, /aria-label="打开导航菜单"/);
  assert.match(phone, /aria-label="对话历史"/);
  const copilot = panel("copilot");
  assert.ok(copilot.includes(workbench.emptyReader), "docking preserves the workbench surface");
  assert.match(copilot, /aria-label="全屏 AI 对话"/);
  assert.doesNotMatch(copilot, /<dialog|打开导航菜单|<h2>对话历史/);
  const reading = panel("copilot", false, { signal_id: "reading", title: "当前样本" });
  assert.match(reading, /一起读这篇文章/);
  assert.match(reading, /移除资料 当前样本/);
  assert.match(reading, /当前<\/small>/);
  assert.match(reading, /最近对话.*相关资料/);
  assert.doesNotMatch(reading, /本地的历史问题/);
  assert.doesNotMatch(reading, /模型历史问题|Codex|Claude/);
  assert.match(reading, /@ 添加资料 · \/ 快捷指令/);
  assert.ok(reading.indexOf("<textarea") < reading.indexOf("相关资料"));
  const saved = localStorage.getItem;
  localStorage.getItem = () => null;
  assert.doesNotMatch(panel("copilot", false, { signal_id: "reading", title: "当前样本" }), /查看当前文章的摘要和来源|快捷提问|还没有对话/);
  localStorage.getItem = saved;
  assert.doesNotMatch(reading, /深度研究|概括这篇文章|LangSmith/);
  const closed = panel("closed");
  assert.match(closed, /Copilot/);
  assert.doesNotMatch(closed, /<textarea/);
});

test("live and saved research show user-facing steps without framework names", () => {
  for (const engine of ["langgraph", "native"]) {
    const flow = { engine, nodes: ["scope", "read"], elapsed_ms: { scope: 26 } };
    for (const live of [true, false]) {
      const html = renderToStaticMarkup(createElement(ResearchPath, { flow, live }));
      assert.match(html, /范围.*26 ms.*阅读/);
      assert.doesNotMatch(html, /langgraph|native|自研|研究引擎/i);
    }
  }
});

test("chat displays per-visit timings and keeps implementation details out of the conversation", () => {
  const workflow = {
    engine: "langgraph", nodes: ["chat_model", "chat_tools", "chat_model"], durations_ms: [12, 4, 46],
  };
  const turn = { question: "问", answer: "答", tools: ["search_signals"], workflow };
  const html = renderToStaticMarkup(createElement(Result, { turn, local: false }));
  assert.match(html, /问答过程.*12 ms.*4 ms.*46 ms.*检索站内资料/);
  assert.doesNotMatch(html, /langgraph|自研|search_signals|chat_model/i);
  const live = renderToStaticMarkup(createElement(ResearchPath, { flow: workflow, live: true }));
  assert.equal(live.match(/进行中/g)?.length, 1);
  assert.match(live, /aria-current="step".*整理结果.*进行中/);
});

test("answer links use verified HTTP sources and diagnostics start collapsed", () => {
  const turn = {
    question: "如何比较？",
    answer: "## 结论\n- **重点** [1] 和 [2] <script>test</script>",
    trace_id: "11111111-1111-4111-8111-111111111111",
    research: {
      steps: [],
      found: 2,
      seconds: 1,
      sources: [
        {
          id: 1,
          title: "安全",
          url: "https://example.org/one",
          source: "来源",
          depth: "摘要",
          date: "今日",
          cited: true,
        },
        {
          id: 2,
          title: "纯文本",
          url: "javascript:alert(1)",
          source: "来源",
          depth: "摘要",
          date: "今日",
          cited: true,
        },
      ],
      workflow: { engine: "langgraph", nodes: ["read"], elapsed_ms: { read: 45 } },
    },
  };
  const html = renderToStaticMarkup(createElement(Result, { turn, local: false, onFocusSource: () => {} }));
  assert.equal(html.match(/href="https:\/\/example.org\/one"/g)?.length, 2);
  assert.doesNotMatch(html, /javascript:|<script>|<details[^>]* open|langgraph|自研|研究引擎/i);
  for (const text of [
    "<h3>结论</h3>",
    "<strong>重点</strong>",
    "只问这条资料 [1]",
    "阅读",
    "45 ms",
    "追踪 ID",
    turn.trace_id,
  ])
    assert.ok(html.includes(text), text);
});

test("Workspace responses preserve source, render GFM and bounded charts without loading model HTML", async () => {
  const { AgentAnswer } = await vite.ssrLoadModule("/src/components/AgentAnswer.tsx");
  const text = [
    "## 标题", "", "| a | b |", "|---|---|", "| 1 | 2 |", "",
    "~~~chart", '{"title":"比较","bars":[["A",3],["B",5]]}', "~~~",
    "~~~chart", '{"bars":false}', "~~~",
    "<script>alert(1)</script>", "", "![tracking](https://example.org/x) [bad](javascript:alert(1))",
  ].join("\n");
  const html = renderToStaticMarkup(createElement(AgentAnswer, { text }));
  assert.match(html, /<table>/);
  assert.equal(html.match(/<meter/g).length, 2);
  assert.match(html, /language-chart/);
  assert.match(html, /查看回答原文/);
  assert.doesNotMatch(html, /<script|<img|href="javascript:/);
});

test("agent references link only matching prose and preserve literal code", async () => {
  const { AgentAnswer } = await vite.ssrLoadModule("/src/components/AgentAnswer.tsx");
  const html = renderToStaticMarkup(createElement(AgentAnswer, {
    text: "依据 [1][2] 和 `[1]`",
    citations: [{id:1, title:"原文", source:"新闻", url:"https://example.org/a"},
                {id:2, title:"无效", source:"不安全", url:"javascript:alert(1)"}],
  }));
  assert.equal(html.match(/href="https:\/\/example.org\/a"/g)?.length, 2);
  assert.match(html, /新闻 1<\/a>\[2\]/);
  assert.match(html, /<code>\[1\]<\/code>/);
  assert.doesNotMatch(html, /javascript:/);
});

test("MCP setup offers remote clients without a local installation or automatic token issue", async () => {
  const { PushBoard } = await vite.ssrLoadModule("/src/components/PushBoard.tsx");
  const html = renderToStaticMarkup(createElement(PushBoard, { snap: null, focusMcp: false }));
  assert.match(html, /MCP Server.*Streamable HTTP/);
  assert.match(html, /复制 Codex 命令.*复制 Claude Code 命令/);
  assert.match(html, /启用并生成令牌/);
  assert.doesNotMatch(html, /复制含令牌配置|Discovery One Agent|本机助手/);
});
