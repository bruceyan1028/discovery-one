"""Exercise actual stream consumers with an in-memory trace sink and simulated gateway."""

import io
import json
from unittest.mock import Mock
from urllib.error import HTTPError

import pytest

from app import agent_trace, qa_agent
from scripts.harness_demo import QUESTIONS, example_db, trace

CONFIG = {"model": "private-model", "base_url": "https://private.invalid", "api_key": "private-key"}


@pytest.fixture
def sink(monkeypatch):
    client = Mock()
    monkeypatch.setattr(agent_trace, "_client", lambda: client)
    return client


def spans(sink):
    starts = [call.kwargs for call in sink.create_run.call_args_list]
    ends = {call.args[0]: call.kwargs for call in sink.update_run.call_args_list}
    root = starts[0]["id"]
    assert not starts[0]["parent_run_id"]
    ancestors = {root}
    for span in starts[1:]:
        assert span["trace_id"] == root and span["parent_run_id"] in ancestors
        ancestors.add(span["id"])
    assert len(starts) == len(ends) == sink.update_run.call_count
    assert "private" not in repr(sink.mock_calls)
    return [start | ends[start["id"]] for start in starts]


def stream(delta, usage=None):
    chunks = [{"choices": [{"delta": delta}]}]
    if usage:
        chunks.append({"choices": [], "usage": usage})
    data = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks)
    return io.BytesIO((data + "data: [DONE]\n\n").encode())


def gateway(monkeypatch, *replies):
    opener = Mock()
    opener.open.side_effect = replies
    monkeypatch.setattr(qa_agent, "build_opener", lambda *_: opener)
    return opener


def test_offline_lesson_only_traces_by_explicit_opt_in(tmp_path, sink):
    db = example_db(tmp_path)
    assert "trace_id" not in trace(db, QUESTIONS[0])
    sink.create_run.assert_not_called()
    result = trace(db, QUESTIONS[0], tracing=True)
    runs = spans(sink)
    assert result["trace_id"] == runs[0]["id"]
    assert [r["name"] for r in runs] == [
        "discovery.research",
        "research.scope",
        "context",
        "workflow.scope",
        "workflow.plan",
        "research.plan",
        "workflow.search",
        "research.search",
        "workflow.select",
        "research.select",
        "workflow.read",
        "research.read",
        "research.read",
        "workflow.report",
        "research.report",
        "workflow.citations",
        "research.citations",
    ]
    assert runs[0]["outputs"]["selected"] == 2
    assert runs[-1]["outputs"] == {"valid": 1, "invalid": 0}
    assert not any(text in repr(sink.mock_calls) for text in ("门票", "99 元", "公众号预告"))


def test_restricted_followup_records_only_effective_context(sink, seeded_db, settings, monkeypatch):
    gateway(monkeypatch, stream({"content": "private-answer[2][1]"}))
    body = qa_agent.AskRequest(
        question="仅根据 [2] 回答",
        quote="private-quote",
        mentions=["demo-001"],
        history=[{"question": "private-history", "answer": "private-answer", "sources": {2: "demo-002"}}],
    )
    done = list(qa_agent.ask_stream(seeded_db, settings, CONFIG, body))[-1]
    runs = spans(sink)
    assert done["trace_id"] == runs[0]["id"]
    assert [r["name"] for r in runs[3:]] == [
        "workflow.scope",
        "research.mention",
        "workflow.read",
        "research.read",
        "workflow.report",
        "research.report",
        "workflow.citations",
        "research.citations",
    ]
    assert runs[-3]["inputs"]["history_messages"] == 0
    assert runs[-3]["inputs"]["materials"] == 1
    assert runs[-1]["outputs"] == {"valid": 1, "invalid": 1}
    assert "demo-002" not in repr(sink.mock_calls)


def test_tool_names_and_usage_are_allowlisted(sink, seeded_db, settings, monkeypatch):
    monkeypatch.setenv("DISCOVERY_STREAM_USAGE", "true")
    tools = [
        {"index": 0, "function": {"name": "private-name", "arguments": "private-arg"}},
        {"index": 1, "function": {"name": "stats", "arguments": "{}"}},
    ]
    usage = {"prompt_tokens": 11, "completion_tokens": 4, "private-data": "private-value"}
    opener = gateway(monkeypatch, stream({"tool_calls": tools}), stream({"content": "private-answer"}, usage))
    body = qa_agent.AskRequest(question="private-question")
    events = qa_agent.ask_stream(seeded_db, settings, CONFIG, body)
    done = next(e for e in events if e["type"] == "done")
    # The browser cancels the stream as soon as it receives the final frame.
    events.close()
    runs = spans(sink)
    assert done["trace_id"] == runs[0]["id"]
    assert not runs[0]["error"] and runs[0]["status"] != "cancelled"
    assert [r["name"] for r in runs[3:]] == [
        "workflow.chat_model",
        "chat.model",
        "workflow.chat_tools",
        "tool.unknown",
        "tool.stats",
        "workflow.chat_model",
        "chat.model",
    ]
    assert runs[0]["outputs"]["langgraph"] is True
    assert runs[0]["outputs"]["workflow_nodes"] == 3
    first, model, tools, rejected, stats, last, final = runs[3:]
    assert model["parent_run_id"] == first["id"]
    assert rejected["parent_run_id"] == stats["parent_run_id"] == tools["id"]
    assert final["parent_run_id"] == last["id"]
    assert rejected["error"] and not stats["error"]
    assert runs[-1]["events"][0]["name"] == "new_token"
    assert runs[-1]["outputs"]["usage_metadata"] == {
        "input_tokens": 11,
        "output_tokens": 4,
        "total_tokens": 15,
    }
    assert json.loads(opener.open.call_args.args[0].data)["stream_options"] == {"include_usage": True}


def test_fallback_preserves_both_attempts(sink, seeded_db, settings, monkeypatch):
    gateway(monkeypatch, HTTPError("private-url", 400, "private-detail", {}, None), stream({"content": "ok"}))
    body = qa_agent.AskRequest(question="question")
    assert list(qa_agent.ask_stream(seeded_db, settings, CONFIG, body))[-1]["answer"] == "ok"
    root, *_, initial, failed, fallback, retry = spans(sink)
    assert initial["name"] == fallback["name"] == "workflow.chat_model"
    assert initial["outputs"]["retry_without_tools"] is True
    assert failed["parent_run_id"] == initial["id"]
    assert retry["parent_run_id"] == fallback["id"]
    assert not root["error"] and failed["error"] and not retry["error"]
    assert failed["inputs"]["tools_enabled"] and not retry["inputs"]["tools_enabled"]
    assert retry["inputs"]["attempt"] == 2


def test_closed_and_failed_streams_end_spans(sink, seeded_db, settings, monkeypatch):
    reply = stream({"content": "private-text"})
    gateway(monkeypatch, reply, OSError("private-error"))
    body = qa_agent.AskRequest(question="question")
    events = qa_agent.sse(seeded_db, settings, CONFIG, body)
    assert "workflow" in next(events)
    assert "delta" in next(events)
    events.close()
    assert reply.closed
    root, *_, stage, model = spans(sink)
    assert root["status"] == stage["status"] == model["status"] == "cancelled"
    sink.reset_mock()
    assert "error" in list(qa_agent.sse(seeded_db, settings, CONFIG, body))[-1]
    root, *_, stage, model = spans(sink)
    assert root["error"] and stage["error"] and model["error"]


def test_cancelled_research_releases_the_provider_stream(sink, seeded_db, settings, monkeypatch):
    reply = stream({"content": "private-partial"})
    gateway(monkeypatch, reply)
    body = qa_agent.AskRequest(
        question="仅根据 [2] 回答",
        history=[{"question": "private-history", "answer": "private-answer", "sources": {2: "demo-002"}}],
    )
    events = qa_agent.ask_stream(seeded_db, settings, CONFIG, body)
    assert next(e for e in events if e["type"] == "delta")["text"] == "private-partial"
    events.close()
    assert reply.closed
    root, *_, model = spans(sink)
    assert model["name"] == "research.report"
    assert root["status"] == model["status"] == "cancelled"
