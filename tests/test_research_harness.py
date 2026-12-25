"""Offline regression coverage using the demo corpus and a scripted SSE gateway."""

import io
import json
from urllib.error import HTTPError

import pytest
from fastapi.testclient import TestClient

from app import model_settings, qa_agent
from app import research_harness as rh
from app.api import create_app

PATH = "/api/ai/ask-stream"
AUTH = {"Authorization": "Bearer test-token"}


@pytest.fixture
def client(settings, seeded_db):
    model_settings.save(settings, {"base_url": "https://example.invalid/v1", "model": "test"})
    return TestClient(create_app(settings, seeded_db))


def stream(*deltas, complete=True):
    data = b"".join(b"data: " + json.dumps({"choices": [{"delta": d}]}).encode() + b"\n\n" for d in deltas)
    return io.BytesIO(data + (b"data: [DONE]\n\n" if complete else b""))


@pytest.fixture
def gateway(monkeypatch):
    class Gateway:
        requests = []
        responses = []

        def reply(self, *values):
            self.responses.extend(stream({"content": v}) if isinstance(v, str) else v for v in values)

        def open(self, request, timeout):
            assert request.full_url == "https://example.invalid/v1/chat/completions"
            self.requests.append(json.loads(request.data))
            response = self.responses.pop(0)
            if isinstance(response, Exception):
                raise response
            return response

    stub = Gateway()
    monkeypatch.setattr(qa_agent, "build_opener", lambda *_: stub)
    return stub


def ask(client, question="比较两项研究", mode="research", **kwargs):
    res = client.post(PATH, headers=AUTH, json=dict(question=question, mode=mode, **kwargs))
    assert res.status_code == 200, res.text
    assert res.headers["content-type"].startswith("text/event-stream")
    assert res.headers["cache-control"] == "no-store"
    return [json.loads(line[5:]) for line in res.text.splitlines() if line.startswith("data:")]


def test_research(client, seeded_db, gateway):
    seeded_db.update(
        "signals",
        {"signal_id": "demo-002"},
        {"body": json.dumps([{"text": "内容" * 3000}]), "extract_status": "ok", "url": "javascript:x"},
    )
    gateway.reply(
        '{"queries":["OpenAI Anthropic","openai anthropic","Anthropic"]}',
        '{"read":[2,1,2,999,false]}',
        "依据[1, 2]，存疑[99]",
    )
    events = ask(client)
    done = events[-1]
    assert done["type"] == "done" and done["answer"] == "依据[1][2]，存疑〔来源未核实〕"
    report = done["research"]
    assert report["found"] >= 2
    assert [s["status"] for s in report["steps"]] == ["done"] * 7
    assert [s["depth"] for s in report["sources"]] == ["正文节选", "摘要"]
    assert report["sources"][0]["url"] == ""
    assert all(s["cited"] for s in report["sources"])
    prompt = json.loads(gateway.requests[-1]["messages"][-1]["content"])
    assert len(prompt["materials"][0]["body"]) == 3500
    assert "内容" not in json.dumps(report, ensure_ascii=False)
    assert [e["text"] for e in events if e["type"] == "delta"] == ["依据[1, 2]，存疑[99]"]


def test_followup(client, gateway):
    previous = [{"question": "上一个问题", "answer": "见[2]", "sources": {"2": "demo-002"}}]
    gateway.reply("解释[2]")
    done = ask(client, "仅根据 [2] 解释", history=previous, mentions=["demo-001"])[-1]
    assert done["answer"] == "解释[2]"
    assert len(gateway.requests) == 1
    assert [(s["id"], s["recordId"]) for s in done["research"]["sources"]] == [(2, "demo-002")]
    assert "没有这个引用" in ask(client, "仅根据 [3] 解释", history=previous)[-1]["message"]
    previous[0]["sources"]["2"] = "gone"
    assert "不可用" in ask(client, "仅根据 [2] 解释", history=previous)[-1]["message"]
    assert len(gateway.requests) == 1


def test_priority_and_limits(client, gateway):
    gateway.reply('{"queries":["agent","AI","model","framework"]}', '{"read":[2,3,4,5,6]}', "结果[1]")
    report = ask(client, mentions=["demo-006"])[-1]["research"]
    assert report["sources"][0]["recordId"] == "demo-006"
    assert len(report["sources"]) == rh.MAX_READS
    assert len(report["steps"][0]["queries"]) == rh.MAX_SEARCHES
    assert report["found"] <= 1 + rh.MAX_SEARCHES * rh.MAX_RESULTS


def test_no_hits_vs_failed_search(client, gateway, monkeypatch):
    gateway.reply("bad plan", "独立回答", '{"queries":["agent"]}', "仍能回答")
    assert ask(client, "noSuchDemoResult")[-1]["answer"] == "独立回答"

    def fail(*args):
        raise RuntimeError("private detail")

    monkeypatch.setattr(rh, "_search", fail)
    events = ask(client)
    assert events[-1]["answer"] == "仍能回答"
    assert any(event.get("status") == "error" for event in events)
    assert "private detail" not in str(events)
    assert len(gateway.requests) == 4


def test_date_filter(seeded_db, settings):
    seeded_db.update("signals", {"signal_id": "demo-001"}, {"published_at": 1704124800000})
    for day, expected in [("2024-01-01", False), ("2024-01-02", True)]:
        rows = rh._search(seeded_db, settings, "OpenAI", {"since": day, "until": day})
        assert bool(rows) == expected
    with pytest.raises(rh.HarnessError):
        rh._plan({"since": "2026-01-02", "until": "2026-01-01"}, "q")


def test_permissions_and_missing_model(client, settings, gateway):
    assert client.post(PATH, json={"question": "hi"}).status_code == 401
    assert (
        client.post(PATH, headers={"Authorization": "Bearer bad"}, json={"question": "hi"}).status_code == 401
    )
    model_settings.save(settings, {})
    assert client.post(PATH, headers=AUTH, json={"question": "hi"}).status_code == 503
    assert not gateway.requests


@pytest.mark.parametrize(
    "item",
    [
        {"question": " "},
        {"question": "x" * 4001},
        {"mode": "invalid"},
        {"mentions": ["id"] * 4},
        {"mentions": ["https://example.org"]},
        {"base_url": "https://example.org"},
        {"history": [{"role": "system", "content": "hi"}]},
        {"history": [{"question": "q", "answer": "a", "sources": {"1": "https://example.org"}}]},
    ],
)
def test_invalid_input(client, gateway, item):
    assert client.post(PATH, headers=AUTH, json={"question": "hi", **item}).status_code == 422
    assert not gateway.requests


def test_interrupted_stream(client, gateway):
    response = stream({"content": "partial"}, complete=False)
    gateway.reply(response)
    events = ask(client, mode="chat")
    assert [e["type"] for e in events] == ["workflow", "delta", "error"]
    assert "中断" in events[-1]["message"]
    assert response.closed


def test_disconnect(settings, seeded_db, gateway):
    events = qa_agent.ask_stream(seeded_db, settings, {}, qa_agent.AskRequest(question="q", mode="research"))
    assert next(events)["type"] == "workflow"
    assert next(events)["type"] == "step"
    events.close()
    assert not gateway.requests


def test_fragmented_tool_and_context(client, gateway):
    gateway.reply(
        stream(
            {
                "tool_calls": [
                    {"index": 0, "id": "fn", "function": {"name": "search_", "arguments": '{"query":'}}
                ]
            },
            {"tool_calls": [{"index": 0, "function": {"name": "signals", "arguments": '"OpenAI"}'}}]},
        ),
        "结果",
    )
    events = ask(
        client,
        mode="chat",
        quote="原文",
        mentions=["demo-002"],
        history=[{"question": "上一轮", "answer": "上次回答"}],
    )
    assert events[-1]["tools"] == ["search_signals"]
    assert [e for e in events if e["type"] == "tool_result"] == [
        {"type": "tool_result", "name": "search_signals", "ok": True}
    ]
    messages = gateway.requests[-1]["messages"]
    assert messages[1]["content"] == "上一轮"
    assert "原文" in messages[3]["content"] and "Anthropic" in messages[3]["content"]
    assert messages[-1]["tool_call_id"] == "fn"
    assert "demo-001" in messages[-1]["content"]


def test_unknown_tool_and_malformed_args(client, gateway, monkeypatch):
    monkeypatch.setattr(qa_agent.mcp_server, "handle_rpc", lambda *_: pytest.fail("not allowed"))
    gateway.reply(
        stream(
            {
                "tool_calls": [
                    {"index": 0, "function": {"name": "list_sources", "arguments": "{}"}},
                    {"index": 1, "function": {"name": "get_signal", "arguments": "{"}},
                ]
            }
        ),
        "无法检索",
    )
    events = ask(client, mode="chat")
    assert [e["ok"] for e in events if e["type"] == "tool_result"] == [False, False]


def test_tool_fallback_and_error_redaction(client, gateway):
    gateway.reply(HTTPError("private", 400, "private", {}, None), "直接回答", OSError("private"))
    assert ask(client, mode="chat")[-1]["answer"] == "直接回答"
    assert "tools" not in gateway.requests[1]
    failed = ask(client, mode="chat")[-1]
    assert failed["type"] == "error" and "private" not in failed["message"]


def test_failure_to_read_excerpt_uses_summary(client, gateway, monkeypatch):
    gateway.reply('{"queries":["OpenAI"]}', '{"read":[1]}', "结论[1]")

    def fail(*args):
        raise RuntimeError("unavailable")

    monkeypatch.setattr(rh, "_excerpt", fail)
    report = ask(client)[-1]["research"]
    assert report["steps"][-2]["status"] == "error"
    assert report["sources"][0]["depth"] == "摘要"


def test_time_budget(client, gateway, monkeypatch):
    monkeypatch.setattr(rh, "MAX_SECONDS", -1)
    assert "超时" in ask(client)[-1]["message"]
    assert not gateway.requests


def test_research_no_relevant_evidence(client, gateway):
    gateway.reply('{"queries":["OpenAI"]}', '{"read":[]}', "通用回答")
    done = ask(client)[-1]
    assert done["research"]["found"] > 0 and not done["research"]["sources"]
    assert done["answer"] == "通用回答"
    assert len(gateway.requests) == 3


@pytest.mark.parametrize(
    ("mode", "question"),
    [
        ("research", "仅根据 [2] 回答，门票多少钱？"),
        ("research", "只用【2】回答，门票多少钱？"),
        ("chat", "仅根据 [2] 回答，门票多少钱？"),
    ],
)
def test_only_source_isolates_model_input(client, gateway, monkeypatch, mode, question):
    # A correct-looking sources list can hide unrelated facts in the model input.
    past = [
        {
            "question": "旧问题",
            "answer": "预告称票价 99 元 [1]。访谈只说要预约 [2]。",
            "sources": {1: "demo-001", 2: "demo-002"},
        }
    ]
    monkeypatch.setattr(rh, "_search", lambda *_: pytest.fail("restricted question searched the corpus"))
    gateway.reply("材料未提到价格 [2]。额外引用[1]")
    result = ask(client, question, mode, history=past, quote="划线内容", mentions=["demo-001"])[-1]
    assert len(gateway.requests) == 1
    request = gateway.requests[0]
    assert [m["role"] for m in request["messages"]] == ["system", "user"]
    assert "tools" not in request
    assert all(text not in str(request) for text in ("旧问题", "99 元", "划线内容", "demo-001"))
    payload = json.loads(request["messages"][-1]["content"])
    assert payload["question"] == question
    assert [(s["id"], s["recordId"]) for s in payload["materials"]] == [(2, "demo-002")]
    assert result["answer"] == "材料未提到价格 [2]。额外引用〔来源未核实〕"
    steps = result["research"]["steps"]
    assert len(steps) == 3 and "仅核对 [2]" in steps[0]["label"]
    assert steps[1]["label"].startswith("核对 · ") and steps[2]["label"] == "整理结论"


@pytest.mark.parametrize("question", ["仅根据 [1, 2] 对比", "仅依据 [1] 和 [2] 对比"])
def test_exclusive_multiple_sources(client, gateway, monkeypatch, question):
    monkeypatch.setattr(rh, "_search", lambda *_: pytest.fail("must not expand a restricted request"))
    gateway.reply("对比[1][2]")
    history = [{"question": "q", "answer": "a", "sources": {1: "demo-001", 2: "demo-002"}}]
    done = ask(client, question, history=history, mentions=["demo-003"])[-1]
    assert [s["id"] for s in done["research"]["sources"]] == [1, 2]


@pytest.mark.parametrize("question", ["参考 [2]，只用一句话概括", "不仅根据 [2]，还要查其他资料"])
def test_open_ended_followup_keeps_context(client, gateway, question):
    gateway.reply('{"queries":["OpenAI"]}', '{"read":[2]}', "还有其他资料[1][2]")
    history = [{"question": "旧问题", "answer": "旧回答", "sources": {2: "demo-002"}}]
    done = ask(client, question, history=history)[-1]
    assert len(gateway.requests) == 3
    assert gateway.requests[0]["messages"][1]["content"] == "旧问题"
    assert done["research"]["found"] >= 2
    assert done["research"]["sources"][0]["id"] == 2


@pytest.mark.parametrize("question", ["只看【3】", "仅根据 [2, 9] 回答", "仅根据 [2-4] 回答"])
def test_bad_scope_stops_before_model(client, gateway, question):
    history = [{"question": "q", "answer": "a", "sources": {2: "demo-002"}}]
    assert ask(client, question, history=history)[-1]["type"] == "error"
    assert not gateway.requests


def test_lesson_replays_actual_scope_changes(tmp_path, monkeypatch):
    from scripts.harness_demo import QUESTIONS, example_db, trace

    monkeypatch.setattr(qa_agent, "build_opener", lambda *_: pytest.fail("lesson must stay offline"))
    db = example_db(tmp_path)
    opened, restricted, unavailable = [trace(db, question) for question in QUESTIONS]
    assert opened["searches"] == ["门票"]
    assert [call["stage"] for call in opened["calls"]] == ["规划", "筛选", "回答"]
    assert opened["calls"][-1]["sources"] == [1, 2]
    assert "99 元" in opened["answer"]
    assert restricted["searches"] == []
    assert restricted["calls"] == [{"stage": "回答", "sources": [2], "history": 0, "price": False}]
    assert "99 元" not in restricted["answer"]
    assert unavailable["calls"] == unavailable["searches"] == []
    assert "没有这个引用" in unavailable["answer"]


def test_reference_in_question_cannot_expand_a_restriction(client, gateway):
    history = [{"question": "q", "answer": "a", "sources": {1: "demo-001", 2: "demo-002"}}]
    gateway.reply("【摘要】未提及【2】，其他资料［1］")
    done = ask(client, "仅根据 [2] 回答，[1] 的说法能否证实？", history=history)[-1]
    assert [s["recordId"] for s in done["research"]["sources"]] == ["demo-002"]
    assert done["answer"] == "【摘要】未提及[2]，其他资料〔来源未核实〕"


def test_unrestricted_chat_may_contain_bracketed_numbers(client, gateway):
    gateway.reply("是序号。")
    assert ask(client, "列表 [1] 代表什么？", mode="chat")[-1]["answer"] == "是序号。"
    assert gateway.requests[0]["tools"]
