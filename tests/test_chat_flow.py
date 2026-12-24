"""Exercise chat routing with real LangGraph checkpoints and scripted provider I/O."""

import json
from unittest.mock import Mock
from urllib.error import HTTPError

import pytest

from app import agent_trace, chat_flow, qa_agent


@pytest.fixture
def provider(monkeypatch):
    monkeypatch.setenv("DISCOVERY_STUDIO_PORT", "")
    replies, requests = [], []

    def complete(config, messages, limit, tools, *, step):
        requests.append((list(messages), bool(tools)))
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, list):
            return "private-preamble", reply
        for part in reply:
            yield {"type": "delta", "text": part}
        return "".join(reply), []

    tool = Mock(return_value=(True, "private-tool-result"))
    monkeypatch.setattr(qa_agent, "_completion", complete)
    monkeypatch.setattr(qa_agent, "_tool", tool)
    return replies, requests, tool


def calls(count):
    return [
        {"id": f"private-id-{n}", "function": {"name": "stats", "arguments": '{"query":"private-arg"}'}}
        for n in range(count)
    ]


def check_path(events, nodes):
    final = events[-1]
    assert final["type"] == "done" and "research" not in final
    times = final["workflow"]["durations_ms"]
    assert len(times) == len(nodes) and all(type(ms) is int and ms >= 0 for ms in times)
    assert final["workflow"] == {"engine": "langgraph", "nodes": nodes, "durations_ms": times}
    frames = [event for event in events if event["type"] == "workflow"]
    assert frames == [
        {"type": "workflow", "engine": "langgraph", "nodes": nodes[: i + 1], "durations_ms": times[:i]}
        for i in range(len(nodes))
    ]


def test_repeated_tool_batches_stream_once_and_leave_only_decisions_in_checkpoints(
    settings, seeded_db, provider, monkeypatch
):
    replies, requests, tool = provider
    assert chat_flow.build_graph(studio=True).checkpointer is None
    graphs = []
    build = chat_flow.build_graph

    def capture():
        graphs.append(build())
        return graphs[-1]

    monkeypatch.setattr(chat_flow, "build_graph", capture)
    replies.extend([calls(2), calls(1), ("private-", "answer"), ("direct",)])
    request = qa_agent.AskRequest(question="private-question", quote="private-quote")
    assert request.engine == "langgraph"
    events = list(qa_agent.ask_stream(seeded_db, settings, {}, request, tracing=False))
    check_path(events, ["chat_model", "chat_tools", "chat_model", "chat_tools", "chat_model"])
    assert [e["text"] for e in events if e["type"] == "delta"] == ["private-", "answer"]
    assert events[-1]["answer"] == "private-answer"
    assert events[-1]["tools"] == ["stats"] * 3
    assert tool.call_count == 3 and len(requests) == 3
    assert requests[1][0][-3]["content"] == "private-preamble"
    assert requests[1][0][-1]["content"] == "private-tool-result"

    # The legacy engine selection applies only to research.
    body = qa_agent.AskRequest(question="private-next", engine="native")
    direct = list(qa_agent.ask_stream(seeded_db, settings, {}, body, tracing=False))
    check_path(direct, ["chat_model"])
    assert direct[-1]["answer"] == "direct"
    assert graphs[0].checkpointer is not graphs[1].checkpointer
    for graph in graphs:
        checkpoints = list(graph.checkpointer.list(None))
        assert checkpoints and "private-" not in repr(checkpoints)
        assert checkpoints[0].checkpoint["channel_values"]["decision"] == "done"


def test_unsupported_tools_take_the_retry_edge_once(seeded_db, settings, provider):
    replies, requests, tool = provider
    replies.extend([HTTPError("private-url", 422, "private-error", {}, None), ("direct",)])
    body = qa_agent.AskRequest(question="private-question")
    events = list(qa_agent.ask_stream(seeded_db, settings, {}, body, tracing=False))
    check_path(events, ["chat_model", "chat_model"])
    assert [event["type"] for event in events] == ["workflow", "notice", "workflow", "delta", "done"]
    assert [enabled for _, enabled in requests] == [True, False]
    assert "private-" not in repr(events)
    tool.assert_not_called()


@pytest.mark.parametrize(
    ("batch_sizes", "completed", "error"),
    [([1] * qa_agent.MAX_ROUNDS, qa_agent.MAX_ROUNDS, "轮次"), ([11, 2], 11, "次数")],
)
def test_limits_stop_before_an_extra_request(
    batch_sizes, completed, error, settings, seeded_db, provider, monkeypatch
):
    replies, requests, tool = provider
    monkeypatch.setattr(agent_trace, "_client", lambda: None)
    replies.extend(calls(count) for count in batch_sizes)
    body = qa_agent.AskRequest(question="q")
    events = [json.loads(frame[5:]) for frame in qa_agent.sse(seeded_db, settings, {}, body)]
    assert events[-1]["type"] == "error" and error in events[-1]["message"]
    assert not any(event["type"] == "done" for event in events)
    assert len(requests) == len(batch_sizes)
    assert tool.call_count == completed


def test_cancel_during_tool_batch_never_runs_remaining_calls(settings, seeded_db, provider, monkeypatch):
    replies, requests, tool = provider
    replies.append(calls(2))
    sink = Mock()
    monkeypatch.setattr(agent_trace, "_client", lambda: sink)
    stream = qa_agent.ask_stream(seeded_db, settings, {}, qa_agent.AskRequest(question="private-question"))
    assert next(event for event in stream if event["type"] == "tool_result")["ok"]
    stream.close()
    assert tool.call_count == len(requests) == 1
    assert sink.create_run.call_count == sink.update_run.call_count
    assert sink.update_run.call_args.kwargs["status"] == "cancelled"
    assert sink.update_run.call_args.kwargs["outputs"]["workflow_nodes"] == 2
    assert "private-" not in repr(sink.mock_calls)
