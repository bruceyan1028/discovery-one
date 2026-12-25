import json

import pytest
from fastapi.testclient import TestClient

from app import agent_bridge as bridge

BASE = f"http://127.0.0.1:{bridge.PORT}"
HEADERS = {"Origin": bridge.ORIGIN, "Authorization": "Bearer test"}
BODY = {"agent": "codex", "question": "private", "signals": [{"title": "a", "source": "b", "summary": "c"}]}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "false")
    monkeypatch.setattr(bridge.agents, "_binary", lambda agent: "/fake")
    monkeypatch.setattr(bridge, "approve", lambda agent, origin: True)
    monkeypatch.setattr(bridge.secrets, "token_urlsafe", lambda size: "test")
    app = bridge.create_bridge()
    with TestClient(app, base_url=BASE, client=("127.0.0.1", 1234)) as http:
        assert http.post("/codex/connect", headers=HEADERS, json={}).status_code == 200
        yield http


def test_origin_and_pairing(client, monkeypatch):
    preflight = client.options("/codex/verify", headers={"Origin": bridge.ORIGIN})
    assert preflight.status_code == 204
    assert preflight.headers["Access-Control-Allow-Origin"] == bridge.ORIGIN
    for key, value in [("Origin", bridge.ORIGIN + ".evil"), ("Host", "localhost"), ("Via", "proxy"),
                       ("Authorization", "Bearer wrong")]:
        assert client.post("/codex/ask", headers=HEADERS | {key: value}, json=BODY).status_code in (401, 403)
    assert client.post("/claude/ask", headers=HEADERS, json=BODY).status_code == 401
    assert client.post("/codex/ask", headers=HEADERS, json=BODY | {"agent": "claude"}).status_code == 403
    monkeypatch.setattr(bridge, "time", type("Clock", (), {"monotonic": lambda: float("inf")}))
    assert client.post("/codex/ask", headers=HEADERS, json=BODY).status_code == 401


def test_probe_discards_context_and_ask_preserves_raw_markdown(client, monkeypatch):
    prompts = []
    answer = "    code\n\n  保留空白  \n"

    def invoke(agent, binary, prompt, **options):
        assert options["verify"] is (not prompts)
        assert options["web"] is bool(prompts)
        prompts.append(prompt.decode())
        yield None
        return "\n".join(json.dumps(e) for e in [
            {"type": "item.completed", "item": {"type": "agent_message", "text": answer}},
            {"type": "turn.completed"},
        ])

    monkeypatch.setattr(bridge.agents, "_invoke", invoke)
    for path in ("verify", "ask"):
        response = client.post("/codex/" + path, headers=HEADERS, json=BODY)
        done = [json.loads(line[5:]) for line in response.text.splitlines() if line.startswith("data:")][-1]
        assert done["answer"] == answer
    assert "private" not in prompts[0] and "只回复 OK" in prompts[0]
    assert "private" in prompts[1] and '"summary": "c"' in prompts[1]
