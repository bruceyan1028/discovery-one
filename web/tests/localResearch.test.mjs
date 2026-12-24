import assert from "node:assert/strict";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { runnerImport } from "vite";

const path = fileURLToPath(new URL("../src/lib/localResearch.ts", import.meta.url));
const { module: { localResearch, localMentions } } = await runnerImport(path, { configFile: false });
const article = (id, title, summary = "", url = "") => ({ id, title, summary, url, source: "周刊" });
const prompt = (question, mentions = [], quote = "") => ({ mode: "research", question, mentions, quote });
const articles = [
  article("one", "OpenAI 发布会", "门票 99 元。", "https://example.org/one"),
  article("two", "智能体访谈", "仅提及需要提前预约。", "https://example.org/two"),
  article("three", "监管政策", "关注新规的影响。"),
];

test("rank local titles, source and excerpts, bound results and return only real metadata", () => {
  const more = Array.from({ length: 5 }, (_, n) => article("id" + n, "会议", "OpenAI 参会"));
  const result = localResearch([...more, ...articles, articles[0]], prompt("请帮我查找 openai"), []);
  assert.match(result.answer, /本地检索.*未调用模型/);
  assert.match(result.answer, /\[1\].*OpenAI 发布会\*\*\n门票 99 元。/);
  assert.equal(result.research.found, 6);
  assert.equal(result.research.sources.length, 4);
  assert.equal(result.research.sources[0].url, "https://example.org/one");
  assert.equal(result.research.workflow, undefined);
  assert.equal(result.trace_id, undefined);
  assert.ok(result.research.seconds >= 0);
  assert.equal(localResearch(articles, prompt("近期有哪些 AI 监管政策？"), []).research.sources[0].recordId, "three");
  assert.equal(localResearch(articles, prompt("周刊"), []).research.found, 3);
});

test("only the previous citation maps to a current record, never to stale text, quote or extra mentions", () => {
  const old = localResearch(articles, prompt("比较", ["one", "two"]), []);
  const turns = [old];
  const current = [articles[0], article("two", "更新访谈", "现场报名。"), articles[2]];
  for (const question of ["仅根据 [2] 回答，票价多少？", "只看【2】，不要引入 [1]"]) {
    const result = localResearch(current, prompt(question, ["three"], "99 元"), turns);
    assert.deepEqual(result.research.sources.map((s) => s.id), [2]);
    assert.match(result.answer, /\[2\].*更新访谈\*\*\n现场报名。/);
    assert.doesNotMatch(result.answer, /99|监管|预约|\[1\]/);
  }
  const multi = localResearch(current, prompt("仅根据 [2][1] 对比"), turns);
  assert.deepEqual(multi.research.sources.map((s) => s.id), [2, 1]);
});

test("unknown, stale and malformed restricted references do not fall back to a broad search", () => {
  const old = localResearch(articles, prompt("比较", ["one", "two"]), []);
  for (const question of ["仅根据 [2] 回答 OpenAI", "仅根据 [3] 查 OpenAI", "只看 [1][x] OpenAI"]) {
    const result = localResearch([articles[0]], prompt(question), [old]);
    assert.equal(result.research.found, 0);
    assert.doesNotMatch(result.answer, /99/);
  }
  assert.equal(localResearch(articles, prompt("OpenAI", ["missing"]), []).research.found, 0);
  assert.equal(localResearch(articles, prompt("OpenAI", ["one", "two", "three", "four"]), []).research.found, 0);
});

test("explicit selection, highlights and @ lookup stay within the loaded snapshot", () => {
  const selected = localResearch(articles, prompt("OpenAI", ["two", "two"]), []);
  assert.deepEqual(selected.research.sources.map((s) => s.recordId), ["two"]);
  assert.doesNotMatch(selected.answer, /99/);
  const quoted = localResearch(articles, prompt("解释这段话", [], "需要提前预约"), []);
  assert.equal(quoted.research.sources[0].recordId, "two");
  assert.deepEqual(localMentions(articles, "open"), [{ signal_id: "one", title: "OpenAI 发布会" }]);
  const many = Array.from({ length: 9 }, (_, i) => article("id" + i, "会议"));
  assert.equal(localMentions(many, "").length, 6);
});

test("empty results are explicit and excerpts cannot inject references, markup or unsafe URLs", () => {
  assert.match(localResearch([], prompt("问"), []).answer, /没有加载/);
  assert.match(localResearch(articles, prompt("火星探测"), []).answer, /未找到/);
  assert.match(localResearch(articles, prompt("总结一下"), []).answer, /关键词/);
  for (const url of ["javascript:alert(1)", "data:text/html,test", "//example.org", "https://name@example.org", "https://"]) {
    const a = article("one", "标题 [7]", "前".repeat(300) + "目标 **[8]**", url);
    const result = localResearch([a], prompt("目标"), []);
    assert.equal(result.research.sources[0].url, "");
    assert.match(result.answer, /目标/);
    assert.doesNotMatch(result.answer, /\[[78]\]/);
    assert.ok(result.answer.length < 300);
  }
  assert.match(localResearch([article("bare", "示例")], prompt("示例"), []).answer, /没有摘要/);
});
