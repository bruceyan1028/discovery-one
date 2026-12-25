import assert from "node:assert/strict";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { runnerImport } from "vite";

const path = fileURLToPath(new URL("../src/lib/harness.ts", import.meta.url));
const { module: harness } = await runnerImport(path, { configFile: false });

function stream(...events) {
  const bytes = new TextEncoder().encode(
    events.map((e) => "data: " + JSON.stringify(e) + "\r\n\r\n").join(""),
  );
  return new ReadableStream({
    start(controller) {
      for (const b of bytes) controller.enqueue(Uint8Array.of(b));
      controller.close();
    },
  });
}

test("show millisecond timings without inventing timings for old records", () => {
  assert.equal(harness.researchDuration(), "");
  assert.equal(harness.researchDuration(-1), "");
  assert.equal(harness.researchDuration(0), "＜1 ms");
  assert.equal(harness.researchDuration(37), "37 ms");
  assert.equal(harness.researchDuration(1220), "1.2 秒");
});

test("split UTF-8 and the final verified answer", async () => {
  const progress = [];
  const delta = { type: "delta", text: "参考[9]" };
  const result = await harness.readAnswer(
    stream(delta, { type: "done", answer: "参考〔来源未核实〕" }),
    (e) => progress.push(e),
  );
  assert.deepEqual(progress, [delta]);
  assert.equal(result.answer, "参考〔来源未核实〕");
});

test("request payloads leave orchestration to the server even when following legacy threads", () => {
  const question = { mode: "research", question: "问", mentions: [], quote: "" };
  const legacy = { ...question, answer: "答", research: { sources: [], workflow: { engine: "native" } } };
  assert.deepEqual(harness.requestFor(question, []), { ...question, history: [] });
  assert.doesNotMatch(JSON.stringify(harness.requestFor({ ...question, engine: "native" }, [legacy])), /engine/);
  const chat = { ...question, mode: "chat" };
  assert.deepEqual(harness.requestFor(chat, []), { ...chat, history: [] });
});

test("repeated chat steps keep individual times out of model history", async () => {
  const workflow = {
    engine: "langgraph", nodes: ["chat_model", "chat_tools", "chat_model"], durations_ms: [12, 4, 46],
  };
  const done = await harness.readAnswer(stream({ type: "done", answer: "答", workflow }), () => {});
  assert.deepEqual(done.workflow, workflow);
  assert.deepEqual(harness.workflowPath(done.workflow), ["分析问题", "调用工具", "整理结果"]);
  assert.deepEqual(harness.historyFor([{ ...done, question: "问" }], "chat"), [
    { question: "问", answer: "答", sources: {} },
  ]);
});

test("live workflow snapshots and the completed path stay distinct from prompt history", async () => {
  const progress = [];
  const snapshot = { type: "workflow", engine: "langgraph", nodes: ["scope", "read"] };
  const workflow = { engine: "langgraph", nodes: ["scope", "read", "report", "citations"] };
  const research = { workflow, sources: [], steps: [], found: 0, seconds: 1 };
  const answer = await harness.readAnswer(
    stream(snapshot, { type: "done", answer: "答", research }),
    (event) => progress.push(event),
  );
  assert.deepEqual(progress, [snapshot]);
  assert.deepEqual(harness.workflowPath(progress[0]), ["范围", "阅读"]);
  assert.deepEqual(harness.workflowPath(answer.research.workflow), ["范围", "阅读", "作答", "核对引用"]);
  assert.deepEqual(harness.historyFor([{ ...answer, question: "问" }], "research"), [
    { question: "问", answer: "答", sources: {} },
  ]);
});

test("native and early-stop paths show only observed nodes, and legacy reports have no path", () => {
  const nodes = ["scope", "plan", "search", "select", "read", "report", "citations"];
  const labels = ["范围", "规划", "检索", "筛选", "阅读", "作答", "核对引用"];
  for (const length of [3, 4, 7]) {
    assert.deepEqual(
      harness.workflowPath({ engine: "native", nodes: nodes.slice(0, length) }),
      labels.slice(0, length),
    );
  }
  assert.equal(harness.workflowPath(undefined), undefined);
  assert.equal(harness.workflowPath({ engine: "native", nodes: ["constructor"] }), undefined);
});

test("only valid trace IDs from the final answer are displayed and never sent in history", async () => {
  const id = "21d7fc2c-3e77-4a2f-bc3f-273b1f3b4519";
  const read = (trace_id) =>
    harness.readAnswer(
      stream({ type: "delta", text: "答", trace_id: id }, { type: "done", answer: "答", trace_id }),
      () => {},
    );
  const answer = await read(id);
  assert.equal(answer.trace_id, id);
  assert.deepEqual(harness.historyFor([{ question: "问", ...answer }], "chat"), [
    { question: "问", answer: "答", sources: {} },
  ]);
  for (const invalid of [undefined, null, [id], "bad", id + "<script>", "0".repeat(36)]) {
    assert.equal((await read(invalid)).trace_id, undefined);
  }
});

test("neither an incomplete stream nor an error completes a turn", async () => {
  await assert.rejects(
    harness.readAnswer(stream({ type: "delta", text: "部分" }), () => {}),
    /中断/,
  );
  await assert.rejects(
    harness.readAnswer(stream({ type: "error", message: "未完成" }), () => {}),
    /未完成/,
  );
});

test("bounded history sends record identifiers without URLs or article text", () => {
  const turns = Array.from({ length: 18 }, (_, i) => ({
    question: String(i),
    answer: "答".repeat(2100),
    research: { sources: [{ id: 2, recordId: "s", url: "https://example.org" }] },
  }));
  const history = harness.historyFor(turns, "research");
  assert.equal(harness.historyFor([...turns, ...turns].map(t => ({ ...t, answer: "短" }))).length, 30);
  const large = harness.historyFor(turns.map(t => ({ ...t, answer: "答".repeat(10000) })));
  assert.equal(large.length, 5);
  assert.equal(large.at(-1).answer.length, 8000);
  assert.deepEqual(harness.historyFor(turns, "chat"), history);
  assert.equal(history.length, 18);
  assert.deepEqual(history[0], { question: "0", answer: "答".repeat(2100), sources: { 2: "s" } });
});

test("focusing a different source keeps the question and replaces only the shortcut", () => {
  const draft = harness.focusDraft("门票多少钱？", 1);
  assert.equal(harness.focusDraft(draft, 2), "仅根据 [2] 回答，门票多少钱？");
  assert.equal(harness.emptyDraft(draft), false);
  assert.equal(harness.emptyDraft(harness.focusDraft("", 2)), true);
  assert.equal(harness.emptyDraft("  "), true);
});

const { module: copilot } = await runnerImport(
  fileURLToPath(new URL("../src/lib/copilot.ts", import.meta.url)), { configFile: false },
);
test("only advertise explicitly available agents, including without a Chat Completions model", () => {
  const data = { harness_enabled: true, local_agents: ["claude", "unknown", "codex", "codex"] };
  assert.deepEqual(copilot.responders(), ["local"]);
  assert.deepEqual(copilot.responders({ ...data, harness_enabled: false }), ["local"]);
  assert.deepEqual(copilot.responders({ ...data, llm_enabled: false }), ["local", "codex", "claude"]);
  assert.deepEqual(copilot.responders({ ...data, llm_enabled: true }), ["workspace", "codex", "claude"]);
  assert.equal(new Set(["workspace", "local", "codex", "claude"].map(copilot.historyKey)).size, 4);
});

test("agent dispatch is separate and cannot forward another provider's history or private metadata", async () => {
  const saved = globalThis.fetch;
  const savedStorage = Object.getOwnPropertyDescriptor(globalThis, "localStorage");
  Object.defineProperty(globalThis, "localStorage", { value: { getItem: () => "" }, configurable: true });
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push([url, JSON.parse(options.body)]);
    return new Response(stream({ type: "done", answer: "好" }), { headers: { "Content-Type": "text/event-stream" } });
  };
  try {
    const draft = { question: "问", mode: "chat", quote: "", mentions: ["art1"] };
    const own = { ...draft, answer: "答", responder: "codex", trace_id: "redacted" };
    const result = await harness.ask(draft, [own, ...["local", "claude", "workspace", undefined].map(responder =>
      ({ ...own, responder, answer: "private" }))], new AbortController().signal, () => {}, "codex");
    assert.equal(result.answer, "好");
    assert.deepEqual(calls, [["/api/ai/agent-stream", {
      agent: "codex", question: "问", quote: "", mentions: ["art1"], history: [{ question: "问", answer: "答" }],
    }]]);
  } finally {
    globalThis.fetch = saved;
    if (savedStorage) Object.defineProperty(globalThis, "localStorage", savedStorage);
    else delete globalThis.localStorage;
  }
});

test("only a pristine composer takes the view's default mode", () => {
  const { composerMode } = copilot;
  assert.equal(composerMode("page"), "research");
  assert.equal(composerMode("copilot"), "chat");
  assert.equal(composerMode("page", "chat"), "chat");
  assert.equal(composerMode("copilot", "research"), "research");
  assert.equal(composerMode("page", undefined, "chat"), "chat");
  assert.equal(composerMode("copilot", undefined, "research"), "research");
  assert.equal(composerMode("page", "chat", "research"), "chat");
});

function mockHistory(t) {
  const saved = Object.getOwnPropertyDescriptor(globalThis, "localStorage");
  const values = new Map();
  const storage = {
    getItem: (key) => values.get(key) ?? null,
    setItem: (key, value) => values.set(key, value),
  };
  Object.defineProperty(globalThis, "localStorage", { value: storage, configurable: true });
  t.after(() => {
    if (saved) Object.defineProperty(globalThis, "localStorage", saved);
    else delete globalThis.localStorage;
  });
  return storage;
}

test("split a mixed legacy workspace into real and simulated turns before reusing history", (t) => {
  const { historyKey, historyScope, createThreadStore } = copilot;
  const storage = mockHistory(t);
  const simulated = historyScope("workspace", { llm_simulated: true });
  assert.equal(simulated, historyScope("workspace", { synthetic: true }));
  assert.notEqual(historyKey(simulated), historyKey("workspace"));
  assert.equal(historyScope("codex", { synthetic: true }), "codex");
  const legacy = { question: "旧问题", answer: "旧回答" };
  const live = { question: "问题", answer: "回答", responder: "workspace", simulated: false };
  const fake = { question: "模拟", answer: "模拟回答", responder: "workspace", simulated: true };
  const mixed = [legacy, fake, { ...live, responder: "claude" }, live];
  const threads = (...turns) => [{ id: "a", turns }];
  storage.setItem(historyKey("workspace"), JSON.stringify(threads(...mixed)));
  const store = createThreadStore();
  assert.deepEqual(store.load("workspace"), threads(legacy, live));
  assert.deepEqual(store.load(simulated), threads(fake));
  assert.ok(store.save("workspace", threads(live)));
  assert.deepEqual(createThreadStore().load(simulated), threads(fake));
  assert.ok(store.save(simulated, []));
  assert.deepEqual(createThreadStore().load(simulated), []);
  assert.deepEqual(createThreadStore().load("workspace"), threads(live));
});

test("failed writes and deletions survive a provider switch until storage recovers", (t) => {
  const storage = mockHistory(t);
  const store = copilot.createThreadStore();
  const turns = [{ question: "本地", answer: "答", responder: "local" }];
  const old = [{ id: "a", turns }];
  const next = [{ id: "b", turns }];
  assert.ok(store.save("local", old));
  const write = storage.setItem;
  storage.setItem = () => { throw new Error("quota"); };
  assert.equal(store.save("local", next), false);
  assert.equal(store.hasPending("local"), true);
  assert.deepEqual(store.load("workspace"), []);
  assert.deepEqual(store.load("local"), next);
  assert.equal(store.save("local", []), false);
  assert.deepEqual(store.load("local"), []);
  storage.setItem = write;
  assert.ok(store.save("local", next));
  assert.equal(store.hasPending("local"), false);
  assert.deepEqual(copilot.createThreadStore().load("local"), next);
});

test("failed agent turns show a valid trace ID without accepting arbitrary metadata", async () => {
  const id = "21d7fc2c-3e77-4a2f-bc3f-273b1f3b4519";
  const fail = (trace_id) =>
    harness.readAnswer(stream({ type: "error", message: "连接失败", trace_id }), () => {});
  await assert.rejects(fail(id), { message: "连接失败\n追踪 ID " + id });
  await assert.rejects(fail("unsafe"), { message: "连接失败" });
});

test("Dev uses login cookies and Pages requires explicit pairing without cookies", async (t) => {
  const prior = Object.getOwnPropertyDescriptor(globalThis, "location");
  const saved = globalThis.fetch;
  t.after(() => {
    globalThis.fetch = saved;
    if (prior) Object.defineProperty(globalThis, "location", prior);
    else delete globalThis.location;
  });
  const host = "https://discovery-one-dev.modelbest.co";
  const visit = (url) => Object.defineProperty(globalThis, "location", {
    configurable: true, value: new URL(url),
  });
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push([url, options.credentials, options.headers.Authorization, options.redirect]);
    return new Response(stream({ type: "done", answer: "好" }), { headers: { "Content-Type": "text/event-stream" } });
  };
  const send = (pairing) => harness.ask(
    { mode: "chat", question: "问", quote: "", mentions: [] }, [],
    new AbortController().signal, () => {}, undefined, pairing,
  );
  visit(host + "/app/#/ai");
  await send("ignored");
  assert.deepEqual(calls.pop(), ["/workbench/ai/ask-stream", "same-origin", undefined, "error"]);
  for (const prefix of ["", "app/"]) {
    visit("https://bruceyan1028.github.io/discovery-one/" + prefix + "#/ai");
    await assert.rejects(send(), /请先连接 Dev/);
    assert.equal(calls.length, 0);
    await send("test-pair");
    assert.deepEqual(calls.pop(), [host + "/workbench/ai/ask-stream", "omit", "Bearer test-pair", "error"]);
  }
});

test("Dev CLI requests never reach the workspace or mix agent history", async (t) => {
  const prior = Object.getOwnPropertyDescriptor(globalThis, "location");
  const saved = globalThis.fetch;
  t.after(() => {
    globalThis.fetch = saved;
    if (prior) Object.defineProperty(globalThis, "location", prior);
    else delete globalThis.location;
  });
  Object.defineProperty(globalThis, "location", {
    configurable: true, value: new URL("https://discovery-one-dev.modelbest.co/app/"),
  });
  const signal = new AbortController().signal;
  const prompt = { mode: "chat", question: "问", quote: "", mentions: ["id"] };
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push([url, options.credentials, JSON.parse(options.body)]);
    return new Response(stream({ type: "done", answer: "OK" }), { headers: { "Content-Type": "text/event-stream" } });
  };
  await assert.rejects(harness.ask(prompt, [], signal, () => {}, "claude"), /本机助手/);
  await harness.bridgeAnswer("codex", "test", signal);
  await harness.bridgeAnswer("codex", "test", signal, {
    prompt, turns: [{ responder: "claude", question: "private", answer: "secret" }],
    articles: [{ id: "id", title: "a", source: "b", summary: "c", extra: "private" }],
  });
  assert.equal(calls.length, 2);
  assert.equal(calls[0][0], "http://127.0.0.1:18743/codex/verify");
  assert.equal(calls[1][0], "http://127.0.0.1:18743/codex/ask");
  assert.equal(calls[1][1], "omit");
  assert.deepEqual(calls[1][2].signals, [{ title: "a", source: "b", summary: "c" }]);
  assert.doesNotMatch(JSON.stringify(calls), /private|secret/);
});

function useDevOrigin(t) {
  const prior = Object.getOwnPropertyDescriptor(globalThis, "location");
  Object.defineProperty(globalThis, "location", {
    configurable: true, value: new URL("https://discovery-one-dev.modelbest.co/app/"),
  });
  t.after(() => {
    if (prior) Object.defineProperty(globalThis, "location", prior);
    else delete globalThis.location;
  });
}

test("agent connection verifies the granted session and revokes failed verification", async (t) => {
  useDevOrigin(t);
  const calls = [];
  const token = "a".repeat(43);
  t.mock.method(globalThis, "fetch", async (url, options) => {
    calls.push(url.split("/").at(-1));
    assert.equal(options.credentials, "omit");
    if (url.endsWith("/connect")) return Response.json({ token });
    assert.equal(options.headers.Authorization, "Bearer " + token);
    return new Response(stream({type: "done", answer: "wrong"}), {headers: {"Content-Type": "text/event-stream"}});
  });
  await assert.rejects(harness.connectAgent("claude", new AbortController().signal), /预期回答/);
  assert.deepEqual(calls, ["connect", "verify", "disconnect"]);
});

test("citations preserve attachment order without disclosing URLs to the agent", async (t) => {
  useDevOrigin(t);
  t.mock.method(globalThis, "fetch", async (_, options) => {
    assert.doesNotMatch(options.body, /example.com|javascript:/);
    return new Response(stream({type:"done", answer:"资料 [2]"}), {headers: {"Content-Type":"text/event-stream"}});
  });
  const result = await harness.bridgeAnswer("codex", "token", new AbortController().signal, {
    prompt: {question:"问", mentions:["bad","good"]}, turns: [],
    articles: [
      {id:"good", title:"A", source:"B", summary:"C", url:"https://example.com/"},
      {id:"bad", title:"D", source:"E", summary:"F", url:"javascript:alert(1)"},
    ],
  });
  assert.deepEqual(result.citations, [{id:2, title:"A", source:"B", url:"https://example.com/"}]);
});

test("model selection and files apply only to the current local turn",async t => {
  const prior = Object.getOwnPropertyDescriptor(globalThis, "location");
  const {module:hosting} = await runnerImport(fileURLToPath(new URL("../src/lib/hosting.ts",import.meta.url)),{configFile:false});
  Object.defineProperty(globalThis,"location",{configurable:true,value:{origin:hosting.devHost}});
  t.after(()=>{ if (prior) Object.defineProperty(globalThis,"location",prior); else delete globalThis.location; });
  const { module: uploads } = await runnerImport(fileURLToPath(new URL("../src/lib/uploads.ts",import.meta.url)),{configFile:false});
  const file = new File(["temporary"], "note.md");
  assert.throws(()=>uploads.appendFiles([], [new File(["x"],"file.exe")]));
  assert.throws(()=>uploads.appendFiles([file,file,file,file,file],[file]));
  assert.throws(()=>uploads.appendFiles([], [new File(["x"],"file.png")],false));
  assert.equal(uploads.appendFiles([], [file])[0],file);
  const saved = globalThis.fetch;
  t.after(()=>{globalThis.fetch=saved;});
  const calls = [];
  globalThis.fetch = async (url,options) => {
    calls.push(JSON.parse(options.body));
    return new Response(stream({type:"done",answer:"ok"}),{headers:{"Content-Type":"text/event-stream"}});
  };
  const prompt = {question:"q",mode:"chat",mentions:[],quote:""};
  await harness.bridgeAnswer("claude","token",new AbortController().signal,{prompt,turns:[],articles:[],
    model:"test",effort:"high",files:[{name:"note.md",data:"T0s="}]});
  assert.equal(calls[0].model,"test");
  assert.equal(calls[0].effort,"high");
  assert.equal(calls[0].files[0].name,"note.md");
  const history=harness.historyFor([{...prompt,answer:"ok",attachmentNames:["note.md"]}],"chat");
  assert.doesNotMatch(JSON.stringify(history),/note.md|T0s=/);
});

test("resume only a local conversation from the selected provider and a compatible bridge", async () => {
  const session_id = "11111111-1111-4111-8111-111111111111";
  const resume_token = "b".repeat(32);
  const frame = { type: "done", answer: "答", native: { session_id, resume_token } };
  const native = await harness.readAnswer(stream(frame), () => {}, true);
  assert.deepEqual(native.native, frame.native);
  assert.equal((await harness.readAnswer(stream(frame), () => {})).native, undefined);
  const prompt = { question: "继续", mode: "chat", mentions: [], quote: "" };
  const turn = { ...prompt, ...native, responder: "claude" };
  const payload = copilot.agentRequest("claude", prompt, [turn]);
  assert.equal(payload.resume_token, resume_token);
  assert.doesNotMatch(JSON.stringify(payload), /session_id/);
  assert.equal(copilot.agentRequest("codex", prompt, [turn]).resume_token, undefined);
  assert.equal(copilot.agentRequest("claude", prompt, [turn], 2).resume_token, undefined);
  assert.equal(copilot.agentRequest("claude", prompt, []).resume_token, undefined);
  assert.deepEqual(harness.requestFor(prompt, [turn]).history, []);
  assert.match(harness.resumeCommand(turn), /claude --resume 11111111-/);
  assert.match(harness.resumeCommand({ ...turn, responder: "codex" }), /codex resume 11111111-/);
  assert.equal(harness.resumeCommand({ ...turn, native: { session_id: "invalid && input" } }), undefined);
  assert.equal(harness.toolLabel("web_search"), "搜索网页");
});
