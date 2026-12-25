"""Exercise both research engines against the same local records and scripted model."""

import json
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from app import agent_trace, model_settings, qa_agent, research_harness
from app.api import create_app

PATH = "/api/ai/ask-stream"
NODES = ["scope", "plan", "search", "select", "read", "report", "citations"]
HISTORY = [{"question": "prior", "answer": "hidden", "sources": {"2": "demo-002"}}]


@pytest.fixture
def client(settings, seeded_db, monkeypatch):
    monkeypatch.setattr(agent_trace, "_client", lambda: None)
    model_settings.save(settings, {"base_url": "https://example.invalid/v1", "model": "test"})
    return TestClient(create_app(settings, seeded_db), headers={"Authorization": "Bearer test-token"})


@pytest.fixture
def model(monkeypatch):
    replies, prompts = [], []

    def complete(config, prompt, limit, *, step):
        prompts.append(prompt)
        yield {"type": "delta", "text": replies.pop(0)}

    monkeypatch.setattr(qa_agent, "_completion", complete)
    return replies, prompts


def ask(client, **params):
    payload = {"question": "比较两项研究", "mode": "research", **params}
    response = client.post(PATH, json=payload)
    assert response.status_code == 200
    return [json.loads(line[5:]) for line in response.text.splitlines() if line.startswith("data:")]


def check_path(events, engine, nodes):
    assert events[-1]["type"] == "done"
    report = events[-1]["research"]
    times = report["workflow"]["elapsed_ms"]
    assert list(times) == nodes
    assert all(type(ms) is int and ms >= 0 for ms in times.values())
    assert report["workflow"] == {"engine": engine, "nodes": nodes, "elapsed_ms": times}
    live = [event for event in events if event["type"] == "workflow"]
    if engine == "native":
        assert not live
    else:
        assert [event["nodes"] for event in live] == [nodes[: i + 1] for i in range(len(nodes))]
        assert all(event["engine"] == engine for event in live)
        for i, event in enumerate(live):
            assert event["elapsed_ms"] == {node: times[node] for node in nodes[:i]}


@pytest.mark.parametrize(
    ("replies", "path", "snippet"),
    [
        (['{"queries":["OpenAI"]}', '{"read":[1,1,99]}', "结果[1,9]"], NODES, "结果[1]〔来源未核实〕"),
        (['{"queries":["NoSuchDemoWord"]}', "完成计算"], NODES[:3] + NODES[-2:], "完成计算"),
        (['{"queries":["OpenAI"]}', '{"read":[]}', "完成写作"], NODES[:4] + NODES[-2:], "完成写作"),
    ],
)
def test_engines_match_prompts_results_and_optional_evidence(client, model, replies, path, snippet):
    scripted, prompts = model
    runs = []
    for engine in ("native", "langgraph"):
        scripted.extend(replies)
        prompts.clear()
        events = ask(client, **({"engine": engine} if engine == "native" else {}))
        check_path(events, engine, path)
        assert not scripted and snippet in events[-1]["answer"]
        report = events[-1]["research"]
        report.pop("seconds")
        report.pop("workflow")
        runs.append((prompts.copy(), [event for event in events if event["type"] != "workflow"]))
    assert runs[0] == runs[1]


@pytest.mark.parametrize("engine", ["native", "langgraph"])
def test_restricted_turn_skips_planning_search_and_selection(engine, client, model, monkeypatch):
    scripted, prompts = model
    scripted.append("只看[2]，排除[1]")
    monkeypatch.setattr(research_harness, "_search", lambda *_: pytest.fail("restricted turn searched"))
    events = ask(
        client,
        engine=engine,
        question="仅根据 [2] 回答",
        history=HISTORY,
        quote="private quote",
        mentions=["demo-001"],
    )
    check_path(events, engine, ["scope", "read", "report", "citations"])
    assert events[-1]["answer"] == "只看[2]，排除〔来源未核实〕"
    assert len(prompts) == 1 and len(prompts[0]) == 2
    assert all(value not in repr(prompts) for value in ("hidden", "private quote", "demo-001"))
    assert [row["id"] for row in events[-1]["research"]["sources"]] == [2]

    missing = [{"question": "q", "answer": "a", "sources": {"2": "missing"}}]
    failed = ask(client, engine=engine, question="仅根据 [2] 回答", history=missing)
    assert failed[-1]["type"] == "error" and "不可用" in failed[-1]["message"]
    assert not any(event["type"] == "done" for event in failed)
    assert len(prompts) == 1


def test_unsupported_engine_is_rejected_before_running(client, model):
    response = client.post(PATH, json={"mode": "research", "question": "q", "engine": "untrusted"})
    assert response.status_code == 422
    assert not model[1]


@pytest.mark.parametrize("engine", ["native", "langgraph"])
def test_disconnect_closes_stream_and_never_checks_partial_citations(
    engine, settings, seeded_db, monkeypatch
):
    sink = Mock()
    monkeypatch.setattr(agent_trace, "_client", lambda: sink)
    closed = []

    def complete(config, prompt, limit, *, step):
        try:
            yield {"type": "delta", "text": "partial"}
            pytest.fail("consumer already disconnected")
        finally:
            closed.append(True)

    monkeypatch.setattr(qa_agent, "_completion", complete)
    body = qa_agent.AskRequest(mode="research", engine=engine, question="仅根据 [2] 回答", history=HISTORY)
    events = qa_agent.ask_stream(seeded_db, settings, {}, body)
    assert next(event for event in events if event["type"] == "delta")["text"] == "partial"
    events.close()
    assert closed == [True]
    assert "research.citations" not in [call.kwargs["name"] for call in sink.create_run.call_args_list]
    assert sink.create_run.call_count == sink.update_run.call_count
    assert sink.update_run.call_args.kwargs["status"] == "cancelled"


def test_graph_traces_nest_under_the_correct_stage_and_preserve_root_metrics(client, model, monkeypatch):
    sink = Mock()
    monkeypatch.setattr(agent_trace, "_client", lambda: sink)
    replies, _ = model
    replies.extend(['{"queries":["OpenAI"]}', '{"read":[1]}', "仅依据[1]"])
    events = ask(client, engine="langgraph", question="private-question")
    check_path(events, "langgraph", NODES)

    roots = [call.kwargs for call in sink.create_run.call_args_list]
    starts = {span["name"]: span for span in roots}
    ends = {call.args[0]: call.kwargs for call in sink.update_run.call_args_list}
    root = starts["discovery.research"]["id"]
    assert root == events[-1]["trace_id"]
    assert len(ends) == len(roots)
    assert ends[root]["outputs"]["searches"] == 1
    assert ends[root]["outputs"]["scoped"] is False
    assert ends[root]["outputs"]["langgraph"] is True
    for node in NODES:
        stage = starts[f"workflow.{node}"]
        assert stage["parent_run_id"] == root
        if node != "scope":
            assert starts[f"research.{node}"]["parent_run_id"] == stage["id"]
    assert "private-question" not in repr(sink.mock_calls)


def test_graph_search_failure_is_not_an_empty_result(client, model, monkeypatch):
    replies, prompts = model
    replies.extend(['{"queries":["OpenAI"]}', "继续回答"])

    def failed_search(*args):
        raise RuntimeError("private-detail")

    monkeypatch.setattr(research_harness, "_search", failed_search)
    events = ask(client, engine="langgraph")
    assert events[-1]["type"] == "done" and events[-1]["answer"] == "继续回答"
    assert any(step["status"] == "error" for step in events[-1]["research"]["steps"])
    assert len(prompts) == 2 and "private-detail" not in repr(events)
