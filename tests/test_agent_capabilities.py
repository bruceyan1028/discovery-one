"""General questions, optional evidence, privacy and explicit citation scope."""

import io
import json
from unittest.mock import Mock, patch
from urllib.error import HTTPError

import pytest

from app import qa_agent, research_harness, web_search

WEB = {"title": "Release", "url": "https://example.org/source", "date": "2025-06-01", "excerpt": "Public fact."}
ARTICLE = {"signal_id": "a", "title": "Title", "source": {"name": "Source"},
           "published_at": "2025-06-01", "url": "https://example.org/article", "summary": "Local fact."}


class Gateway:
    def __init__(self, *responses):
        self.responses = iter(responses)
        self.requests = []

    def __call__(self, request, timeout):
        self.requests.append(json.loads(request.data))
        reply = next(self.responses)
        if isinstance(reply, Exception):
            raise reply
        delta = {"content": reply} if isinstance(reply, str) else reply
        frame = {"choices": [{"delta": delta, "finish_reason": "tool_calls" if "tool_calls" in delta else "stop"}]}
        return io.BytesIO(("data: " + json.dumps(frame) + "\n\ndata: [DONE]\n\n").encode())

    def run(self, **kwargs):
        db = kwargs.pop("db", Mock())
        config = dict(base_url="https://model.example/v1", api_key="private", model="demo", open=self)
        body = qa_agent.AskRequest(**kwargs)
        return list(qa_agent.ask_stream(db, None, config, body, tracing=False))


def call(name, query):
    return {"tool_calls": [{"id": "call", "function": {"name": name, "arguments": json.dumps({"query": query})}}]}


def test_chat_search_and_follow_up_with_no_signals():
    gateway = Gateway(call("web_search", "Python release date"), "Released [source](https://example.org/source)")
    history = [{"question": str(i), "answer": "earlier " + str(i)} for i in range(18)]
    with patch.object(web_search, "search", return_value=(True, [WEB])) as search:
        events = gateway.run(db=None, question="上面说的版本什么时候发布？", history=history)
    search.assert_called_once_with("Python release date")
    first, second = gateway.requests
    assert [tool["function"]["name"] for tool in first["tools"]] == ["web_search"]
    assert first["messages"][1] == {"role": "user", "content": "0"}
    assert json.loads(second["messages"][-1]["content"]) == [WEB]
    assert events[-1]["tools"] == ["web_search"]
    assert events[-1]["answer"].startswith("Released")
    assert "Public fact" not in str(events)


def test_chat_honors_no_web_even_if_model_invents_a_call():
    gateway = Gateway(call("web_search", "private"), "本轮不联网")
    with patch.object(web_search, "search") as search:
        events = gateway.run(question="不要联网，写个例子")
    assert not any(tool["function"]["name"] == "web_search" for tool in gateway.requests[0]["tools"])
    search.assert_not_called()
    assert any(e["type"] == "tool_result" and not e["ok"] for e in events)


def test_search_failure_allows_model_to_finish():
    gateway = Gateway(call("web_search", "public data"), "尚未核实，以下是通用步骤。")
    with patch.object(web_search, "_request", side_effect=TimeoutError("private")):
        events = gateway.run(question="查证后解释")
    assert "private" not in str(events)
    assert events[-1]["answer"].startswith("尚未核实")
    assert "暂不可用" in gateway.requests[-1]["messages"][-1]["content"]


def test_tool_rejection_keeps_history_without_inventing_search():
    gateway = Gateway(HTTPError("url", 422, "tools", None, None), "蓝色")
    events = gateway.run(question="我喜欢什么颜色？", history=[dict(question="我喜欢蓝色", answer="好")])
    assert events[-1]["answer"] == "蓝色"
    assert "tools" not in gateway.requests[-1]
    assert gateway.requests[-1]["messages"][1]["content"] == "我喜欢蓝色"
    assert any(e["type"] == "notice" for e in events)


@pytest.mark.parametrize("engine", ["langgraph", "native"])
@pytest.mark.parametrize("local", [[], [ARTICLE], TimeoutError()])
def test_research_no_local_evidence_still_searches_and_reports(engine, local):
    plan = '{"queries":["Python"],"web_queries":["release","release"]}'
    gateway = Gateway(plan, *(['{"read":[]}'] if local == [ARTICLE] else []), "网页 [W1] [W9]，示例 `[W9]`")
    history = [dict(question=str(i), answer="context" + str(i)) for i in range(9)]
    with patch.object(research_harness, "_search", side_effect=[local]), \
            patch.object(web_search, "search", return_value=(True, [WEB])) as search:
        done = gateway.run(mode="research", engine=engine, question="查新版本", history=history)[-1]
    search.assert_called_once_with("release")
    assert "[example.org](<https://example.org/source>)" in done["answer"]
    assert "〔网页未核实〕" in done["answer"] and "`[W9]`" in done["answer"]
    assert done["research"]["web_found"] == 1
    assert done["research"]["sources"] == []
    assert done["research"]["workflow"]["nodes"][-2:] == ["report", "citations"]
    messages = gateway.requests[-1]["messages"]
    assert messages[2]["content"] == "context0"
    assert json.loads(messages[-1]["content"])["web"][0]["excerpt"] == WEB["excerpt"]


@pytest.mark.parametrize("engine", ["langgraph", "native"])
def test_research_can_compose_without_any_search(engine):
    chart = '~~~chart\n{"title":"结果","bars":[["A",3],["B",5]]}\n~~~'
    gateway = Gateway('{"queries":[],"web_queries":["untrusted"]}', chart)
    with patch.object(research_harness, "_search") as local, patch.object(web_search, "search") as web:
        done = gateway.run(mode="research", engine=engine, question="不用联网，把 [3,5] 画成图")[-1]
    assert done["answer"] == chart
    local.assert_not_called()
    web.assert_not_called()


def test_explicit_sources_never_mix_in_web_attachments_or_history():
    gateway = Gateway("结论 [1][4] [W1]")
    history = [{"question": "previous", "answer": "private", "sources": {1: "a"}}]
    with patch.object(research_harness.query, "get_signal", return_value=ARTICLE), \
            patch.object(research_harness, "_excerpt", return_value="text"), \
            patch.object(web_search, "search") as search:
        done = gateway.run(mode="chat", question="仅根据 [1] 回答，结论是什么？", quote="private",
                           history=history, files=[{"name": "secret.txt", "data": "T0s="}])[-1]
    assert done["answer"] == "结论 [1]〔来源未核实〕 〔网页未核实〕"
    assert done["research"]["workflow"]["nodes"] == ["scope", "read", "report", "citations"]
    assert "private" not in str(gateway.requests) and "secret.txt" not in str(gateway.requests)
    search.assert_not_called()


def test_search_only_uses_fixed_endpoint_and_parses_bounded_public_results(monkeypatch):
    monkeypatch.delenv("EXA_API_KEY", raising=False)
    text = "\n".join(f"Title: sample\nURL: {url}\nPublished: 2025-01-01\n" + "a" * 2000 for url in [
        "http://127.0.0.1/secret", "https://a:b@domain.org/", "https://example.org/path",
        "https://example.org/path", "https://example.com/path",
    ])
    result = {"id": 1, "result": {"content": [{"text": text}]}}
    opener = Mock()
    opener.open.return_value = io.BytesIO(("event: message\ndata: " + json.dumps(result) + "\n\n").encode())
    with patch.object(web_search, "build_opener", return_value=opener):
        for invalid in ["", "x" * 241, "alice@example.org", "https://internal/", "sk-secret"]:
            assert not web_search.search(invalid)[0]
        ok, results = web_search.search("public topic")
    assert ok and len(results) == 2
    assert results[0]["url"] == "https://example.org/path"
    assert len(results[0]["excerpt"]) <= 1400
    assert opener.open.call_count == 1
    request = opener.open.call_args.args[0]
    assert request.full_url == web_search.EXA_MCP
    assert "Authorization" not in request.headers
    assert json.loads(request.data)["params"]["arguments"]["query"] == "public topic"


def test_non_tool_gateway_uses_workbench_web_search_for_current_facts():
    gateway = Gateway(HTTPError("url", 400, "tools", None, None), '{"query":"Python release"}', "已查到来源")
    with patch.object(web_search, "search", return_value=(True, [WEB])) as search:
        events = gateway.run(question="联网查一下 Python 新版本", quote="sensitive")
    assert "sensitive" not in str(gateway.requests[1])
    search.assert_called_once_with("Python release")
    assert "Public fact" in gateway.requests[-1]["messages"][-1]["content"]
    assert "tools" not in gateway.requests[-1]
    assert events[-1]["tools"] == ["web_search"]


@pytest.mark.parametrize("question", [
    "不要进行网络搜索", "不使用网页搜索", "仅依据我上传的文件回答", "只使用附件",
    "不要调用 Web Search", "Please use only the provided sources.", "Do not browse the web.",
])
def test_explicit_web_limits(question):
    assert not web_search.allowed(question)


def test_general_web_requests_remain_enabled():
    for question in ["请联网，只用一句话回答", "不要只看站内资料", "最近有什么进展，画个图"]:
        assert web_search.allowed(question)


def test_research_without_index_keeps_web_and_skips_local_lookup():
    gateway = Gateway('{"queries":["Python"],"web_queries":["Python release"]}', "已核实 [W1]")
    with patch.object(research_harness, "_search") as local, \
            patch.object(web_search, "search", return_value=(True, [WEB])) as search:
        done = gateway.run(db=None, mode="research", question="联网查一下 Python 发布情况")[-1]
    local.assert_not_called()
    search.assert_called_once_with("Python release")
    assert done["research"]["web_found"] == 1
    assert WEB["url"] in done["answer"]
