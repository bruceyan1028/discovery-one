"""The optional Studio mirror only observes the LangGraph control plane."""

import json
from unittest.mock import MagicMock

import pytest

from app import chat_flow, graph_driver, research_flow

THREAD = "57a0461b-6b92-4593-8ab8-2bbf2df79ea6"


@pytest.fixture
def mirror(monkeypatch):
    monkeypatch.setenv("DISCOVERY_STUDIO_PORT", "18656")
    conn = MagicMock()
    monkeypatch.setattr(graph_driver, "HTTPConnection", conn)
    response = conn.return_value.getresponse.return_value.__enter__.return_value
    response.status = 200
    response.read.return_value = b"{}"
    return conn


def scripted(turns, *, graph="chat"):
    def stage(name):
        expected, decision = turns.pop(0)
        assert name == expected
        yield "private-model-output"
        if isinstance(decision, Exception):
            raise decision
        return decision

    builder = chat_flow if graph == "chat" else research_flow
    initial = {"decision": "start" if graph == "chat" else False}
    return graph_driver.drive(builder.build_graph(), graph, initial, stage, THREAD)


def calls(mirror):
    return [
        (m, path, json.loads(body))
        for (m, path, body, _), _kwargs in mirror.return_value.request.call_args_list
    ]


def test_mirror_receives_only_routing_state(mirror):
    turns = [("chat_model", "tools"), ("chat_tools", "model"), ("chat_model", "done")]
    assert list(scripted(turns)) == ["private-model-output"] * 3
    assert not turns
    mirror.assert_called_with("127.0.0.1", 18656, timeout=2)
    start, *runs, finish = calls(mirror)
    assert start[2]["thread_id"] == THREAD
    assert start[2]["metadata"]["discovery_graph"] == "chat"
    assert all(path == f"/threads/{THREAD}/runs/wait" for _, path, _ in runs)
    assert [payload for _, _, payload in runs] == [
        {"assistant_id": "chat", "input": {"decision": "start"}},
        *({"assistant_id": "chat", "command": {"resume": d}} for d in ("tools", "model", "done")),
    ]
    assert finish[2]["metadata"]["discovery_status"] == "complete"
    assert "private-" not in repr(mirror.mock_calls)


def test_research_preserves_false_decisions(mirror):
    stages = ["scope", "plan", "search", "report", "citations"]
    assert len(list(scripted([(name, False) for name in stages], graph="research"))) == len(stages)
    assert calls(mirror)[2][2]["command"] == {"resume": False}
    assert calls(mirror)[-1][2]["metadata"]["discovery_status"] == "complete"


def test_mirror_failure_does_not_repeat_a_tool_or_abort_generation(mirror):
    mirror.return_value.request.side_effect = [None, None, TimeoutError()]
    turns = [("chat_model", "tools"), ("chat_tools", "model"), ("chat_model", "done")]
    assert len(list(scripted(turns))) == 3
    assert not turns
    assert len(calls(mirror)) == 3


def test_cancelled_and_failed_are_distinct(mirror):
    stream = scripted([("chat_model", "done")])
    next(stream)
    stream.close()
    assert calls(mirror)[-1][2]["metadata"]["discovery_status"] == "cancelled"
    with pytest.raises(ValueError):
        list(scripted([("chat_model", ValueError("private-error"))]))
    assert calls(mirror)[-1][2]["metadata"]["discovery_status"] == "failed"
    assert "private-" not in repr(mirror.mock_calls)


@pytest.mark.parametrize("port", ["", "70000", "https://example.org", "0"])
def test_disabled_and_invalid_destinations_remain_local(mirror, monkeypatch, port):
    monkeypatch.setenv("DISCOVERY_STUDIO_PORT", port)
    assert list(scripted([("chat_model", "done")])) == ["private-model-output"]
    mirror.assert_not_called()
