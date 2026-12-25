"""No CLI, live settings, credentials or network are needed to exercise this endpoint."""

import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from fastapi.testclient import TestClient

from app import agent_trace
from app import local_agents as agents
from app.api import create_app
from tests.conftest import make_settings

ORIGIN = "http://127.0.0.1:18700"
URL = "/api/ai/agent-stream"
AUTH = {"Authorization": "Bearer test-token"}
HEADERS = {**AUTH, "Origin": ORIGIN}
BODY = {"agent": "codex", "question": "private-question @/fake"}


@pytest.fixture
def local(monkeypatch, settings, seeded_db, tmp_path):
    monkeypatch.setenv("LANGSMITH_TRACING", "false")
    monkeypatch.setenv("DISCOVERY_STUDIO_PORT", "")
    monkeypatch.delenv("DISCOVERY_CLAUDE_USER_SETTINGS", raising=False)
    monkeypatch.setenv("DISCOVERY_LOCAL_AGENTS", "codex, claude")
    monkeypatch.setattr(agents, "sys", SimpleNamespace(platform="darwin"))
    monkeypatch.setattr(agents, "_SANDBOX", sys.executable)
    monkeypatch.setattr(agents, "_binary", lambda name: f"/synthetic/{name}")
    monkeypatch.setattr(agents, "_launch", Mock(side_effect=AssertionError("unmocked CLI")))
    app = create_app(settings, database=seeded_db)
    with TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 43000)) as client:
        yield client


def decode(response):
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/event-stream")
    return [json.loads(line[5:]) for line in response.text.splitlines() if line.startswith("data:")]


def test_admin_and_local_origin_are_both_required(local):
    assert local.post(URL, json=BODY, headers={"Origin": ORIGIN}).status_code == 401
    for invalid in [
        {}, {"Origin": "null"}, {"Origin": ORIGIN + ".evil"},
        {"Origin": "http://localhost:18700"}, {"Origin": "https://127.0.0.1:18700"},
        {"Host": "localhost:18000", "Origin": "http://localhost:18000"},
        {"Host": "attacker.invalid:18700", "Origin": "http://attacker.invalid:18700"},
        *[{"Origin": ORIGIN, key: "cross-site"} for key in (
            "X-Forwarded-For", "Forwarded", "X-Real-IP", "X-Forwarded-Proto", "Via", "Sec-Fetch-Site",
        )],
    ]:
        assert local.post(URL, headers=AUTH | invalid, json=BODY).status_code == 403
    repeated = [*HEADERS.items(), ("Origin", ORIGIN)]
    assert local.post(URL, headers=repeated, json=BODY).status_code == 403
    with TestClient(local.app, base_url=ORIGIN, client=("203.0.113.10", 43000)) as remote:
        assert remote.get("/api/health").json()["local_agents"] == []
        assert remote.post(URL, headers=HEADERS, json=BODY).status_code == 403
    agents._launch.assert_not_called()


def test_health_requires_opt_in_local_access_and_installation(local, seeded_db, monkeypatch, tmp_path):
    health = local.get("/api/health").json()
    assert health["local_agents"] == ["codex", "claude"] and not health["llm_enabled"]
    assert not health["llm_simulated"]
    assert local.get("/api/health", headers={"Origin": "http://elsewhere"}).json()["local_agents"] == []
    settings = make_settings(tmp_path, llm_model="local-simulation", llm_base_url="http://test.invalid")
    with TestClient(create_app(settings, database=seeded_db), base_url=ORIGIN) as simulated:
        health = simulated.get("/api/health").json()
        assert health["llm_simulated"] and health["llm_enabled"]
    monkeypatch.setattr(agents, "_binary", lambda name: None if name == "codex" else "/synthetic/claude")
    assert local.get("/api/health").json()["local_agents"] == ["claude"]
    assert local.post(URL, headers=HEADERS, json=BODY).status_code == 503
    monkeypatch.setenv("DISCOVERY_LOCAL_AGENTS", "/fake,unknown")
    assert local.get("/api/health").json()["local_agents"] == []
    monkeypatch.delenv("DISCOVERY_LOCAL_AGENTS")
    assert local.post(URL, headers=HEADERS, json=BODY | {"agent": "claude"}).status_code == 503
    agents._launch.assert_not_called()


def test_no_arbitrary_commands_urls_history_fields_or_missing_mentions(local):
    turn = {"question": "q", "answer": "a"}
    for extra in [
        {"agent": "sh"}, {"command": "bash"}, {"mentions": ["https://example.org"]},
        {"history": [turn] * 13}, {"history": [turn | {"sources": {"1": "demo-001"}}]},
    ]:
        assert local.post(URL, headers=HEADERS, json=BODY | extra).status_code == 422
    events = decode(local.post(URL, headers=HEADERS, json=BODY | {"mentions": ["missing"]}))
    assert len(events) == 1 and events[0]["type"] == "error"
    agents._launch.assert_not_called()


def test_only_native_binaries_and_symlinks_are_accepted(monkeypatch, tmp_path):
    monkeypatch.setenv("PATH", str(tmp_path))
    target = tmp_path / "native"
    target.write_bytes(b"#!/bin/sh\n")
    target.chmod(0o700)
    (tmp_path / "synthetic-agent").symlink_to(target)
    assert agents._binary("synthetic-agent") is None
    target.write_bytes(b"\xcf\xfa\xed\xfe")
    assert agents._binary("synthetic-agent") == str(target.resolve())


@pytest.mark.parametrize("agent", ["codex", "claude"])
def test_isolated_launch_parameters(agent, monkeypatch, tmp_path):
    monkeypatch.delenv("DISCOVERY_CLAUDE_USER_SETTINGS", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "private-key")
    monkeypatch.setenv("OPENAI_API_KEY", "private-key")
    monkeypatch.setenv("LANGSMITH_API_KEY", "private-key")
    monkeypatch.setenv("HTTPS_PROXY", "private-url")
    monkeypatch.setenv("NO_PROXY", "private-domain, chatgpt.com")
    (tmp_path / "empty-home").mkdir()
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "empty-home")
    with patch.object(agents.subprocess, "Popen") as popen:
        agents._launch(agent, f"/synthetic/{agent}", tmp_path, verify=True)
    args, kwargs = popen.call_args.args[0], popen.call_args.kwargs
    assert args[0] == agents._SANDBOX and not kwargs.get("shell")
    assert kwargs["start_new_session"] and kwargs["stderr"] == subprocess.DEVNULL
    assert kwargs["stdin"] == subprocess.PIPE and kwargs["stdout"] == subprocess.PIPE
    assert kwargs["cwd"].is_relative_to(tmp_path) and not list(kwargs["cwd"].iterdir())
    assert "private-" not in repr((args, kwargs))
    if agent == "codex":
        assert kwargs["env"]["NO_PROXY"] == "chatgpt.com"
        assert any("supports_websockets=false" in arg and "requires_openai_auth=true" in arg for arg in args)
        assert args[-1] == "-" and "--ignore-user-config" in args
        assert args[args.index("--sandbox") + 1] == "read-only"
        assert args[args.index("--web-search") + 1] == "disabled"
        assert {"shell_tool", "unified_exec", "view_image", "plugins", "hooks", "apps"} <= set(args)
    else:
        assert {"--safe-mode", "--restricted", "--strict-mcp-config", "--no-session-persistence"} <= set(args)
        assert args[args.index("--tools") + 1] == ""
        assert kwargs["env"]["CLAUDE_CODE_TMPDIR"] == str(tmp_path)
        assert kwargs["env"]["CLAUDE_CODE_MAX_RETRIES"] == "0"
        assert ".claude/settings.json" not in repr(args)


def test_claude_user_settings_opt_in_grants_one_read_only_path(monkeypatch, tmp_path):
    home = tmp_path / "home"
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    settings = home / ".claude/settings.json"
    settings.parent.mkdir(parents=True)
    settings.write_text('{"synthetic":"private-fixture"}')
    monkeypatch.setenv("DISCOVERY_CLAUDE_USER_SETTINGS", "1")
    monkeypatch.setattr(Path, "home", lambda: home)
    with patch.object(agents.subprocess, "Popen") as popen, patch.object(Path, "read_text") as read:
        agents._launch("claude", "/synthetic/claude", scratch, verify=True)
        read.assert_not_called()
    args = popen.call_args.args[0]
    assert args[args.index("--settings") + 1] == str(settings)
    assert f"SETTINGS={settings}" in args
    assert '(allow file-read* (literal (param "SETTINGS")))' in args[args.index("-p") + 1]
    assert "private-fixture" not in repr(popen.call_args)
    assert {"--safe-mode", "--restricted", "--strict-mcp-config", "--disable-slash-commands"} <= set(args)
    assert args[args.index("--tools") + 1] == ""
    assert not list(scratch.rglob("settings.json"))


def fake_launch(script):
    # Real pipes and real subprocess cleanup, with only a self-contained test program.
    def launch(agent, binary, tmp, **options):
        return subprocess.Popen(
            [sys.executable, "-I", "-B", "-c", script], start_new_session=True, env={}, cwd=tmp,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        )
    return Mock(side_effect=launch)


@pytest.mark.parametrize("agent", ["codex", "claude"])
def test_cli_success_with_redacted_trace_and_explicit_context(local, agent, monkeypatch, tmp_path):
    sink = Mock()
    monkeypatch.setattr(agent_trace, "_client", lambda: sink)
    capture = tmp_path / "capture"
    usage = {"input_tokens": 12, "output_tokens": 3}
    text = "private-result"
    if agent == "codex":
        output = "\n".join(map(json.dumps, [
            {"type": "item.completed", "item": {"type": "error", "severity": "warning", "message": "secret-warning"}},
            {"type": "error", "message": "Reconnecting... secret-network"},
            {"type": "item.completed", "item": {"type": "reasoning", "text": "secret-reasoning"}},
            {"type": "item.completed", "item": {"type": "agent_message", "text": text}},
            {"type": "turn.completed", "usage": usage},
        ]))
    else:
        output = json.dumps({
            "type": "result", "subtype": "success", "result": text, "usage": usage, "session_id": "secret-id",
        })
    launch = fake_launch(
        f"import sys, pathlib; pathlib.Path({str(capture)!r}).write_bytes(sys.stdin.buffer.read()); print({output!r})"
    )
    monkeypatch.setattr(agents, "_launch", launch)
    history = [{"question": "private-q", "answer": "private-a"}] * 12
    payload = BODY | {"agent": agent, "mentions": ["demo-001"], "quote": "private-quote", "history": history}
    events = decode(local.post(URL, json=payload, headers=HEADERS))
    assert [event["type"] for event in events] == ["workflow", "delta", "notice", "done"]
    done = events[-1]
    assert done["answer"] == events[1]["text"] == text and done["tools"] == []
    assert done["workflow"]["nodes"] == ["chat_model"] and "secret-" not in repr(events)
    starts = [call.kwargs for call in sink.create_run.call_args_list]
    assert done["trace_id"] == starts[0]["id"] and "private-" not in repr(sink.mock_calls)
    assert [span["name"] for span in starts][-2:] == ["workflow.chat_model", f"agent.{agent}"]
    assert starts[-1]["parent_run_id"] == starts[-2]["id"]
    outputs = {call.args[0]: call.kwargs["outputs"] for call in sink.update_run.call_args_list}
    assert outputs[starts[-1]["id"]]["usage_metadata"]["total_tokens"] == 15
    assert "@" not in capture.read_text()
    question, context = capture.read_text().split("\n\n", 1)
    prompt = json.loads(context.split("\n", 1)[1])
    assert prompt["history"] == history and question.replace(r"\u0040", "@") == BODY["question"]
    assert prompt["quote"] == payload["quote"] and len(prompt["signals"]) == 1
    assert prompt["signals"][0]["signal_id"] == "demo-001" and "url" not in prompt["signals"][0]
    launch.assert_called_once()
    assert not launch.call_args.args[-1].exists()


@pytest.mark.parametrize(("agent", "output"), [
    ("codex", '{"type":"error","message":"secret-error"}'),
    ("codex", '{"type":"item.completed","item":{"type":"command_execution","text":"secret-output"}}'),
    ("claude", '{"type":"result","subtype":"success","is_error":true,"result":"secret-output"}'),
    ("claude", "secret-not-json"),
])
def test_never_retries_or_exposes_untrusted_cli_output(local, agent, output, monkeypatch):
    launch = fake_launch(f"import sys; sys.stdin.read(); print({output!r})")
    monkeypatch.setattr(agents, "_launch", launch)
    events = decode(local.post(URL, headers=HEADERS, json=BODY | {"agent": agent}))
    assert [event["type"] for event in events] == ["workflow", "error"]
    assert "secret-" not in repr(events)
    launch.assert_called_once()


@pytest.mark.parametrize("cancel", [False, True])
def test_timeout_or_close_reaps_process_and_releases_slot(local, settings, seeded_db, monkeypatch, cancel):
    children = []
    launch = fake_launch("import time; time.sleep(60)")

    def start(*args, **kwargs):
        children.append(launch(*args, **kwargs))
        return children[-1]

    monkeypatch.setattr(agents, "_launch", start)
    monkeypatch.setattr(agents, "_TIMEOUT", 10 if cancel else 0)
    stream = agents.sse(seeded_db, settings, agents.AgentRequest(**BODY), "/synthetic/codex")
    assert "workflow" in next(stream)
    if cancel:
        assert next(stream).startswith(":")
        assert children[0].poll() is None
        assert decode(local.post(URL, headers=HEADERS, json=BODY))[-1]["type"] == "error"
        stream.close()
    else:
        assert "超时" in next(stream)
    launch.assert_called_once()
    assert children[0].poll() is not None and not agents._BUSY.locked()
    assert not launch.call_args.args[-1].exists()


@pytest.mark.parametrize("error", [
    {"type": "item.completed", "item": {"type": "error", "severity": "error"}},
    {"type": "turn.failed"},
    {"type": "error", "message": "Unexpected"},
])
def test_codex_terminal_failures_cannot_be_overridden(error):
    raw = "\n".join(map(json.dumps, [
        error,
        {"type": "item.completed", "item": {"type": "agent_message", "text": "ignored"}},
        {"type": "turn.completed"},
    ]))
    with pytest.raises(agents.HarnessError):
        agents._parse("codex", raw, Mock())


@pytest.mark.parametrize(("message", "category", "label"), [
    ("stream disconnected", "network", "连接失败"),
    ("401 Unauthorized", "login", "登录"),
    ("429 Too Many Requests", "limit", "上限"),
    ("unexpected", "cli", "未能完成"),
])
def test_only_safe_failure_tags_and_trace_id_return(local, monkeypatch, message, category, label):
    sink = Mock()
    monkeypatch.setattr(agent_trace, "_client", lambda: sink)
    event = json.dumps({"type": "turn.failed", "error": {"message": message + " secret-value"}})
    launch = fake_launch(f"import sys; sys.stdin.read(); print({event!r}); sys.exit(1)")
    monkeypatch.setattr(agents, "_launch", launch)
    events = decode(local.post(URL, json=BODY, headers=HEADERS))
    assert events[-1]["type"] == "error" and label in events[-1]["message"]
    assert events[-1]["trace_id"] == sink.create_run.call_args_list[0].kwargs["id"]
    assert any(call.kwargs["outputs"].get("failure_" + category) for call in sink.update_run.call_args_list)
    assert "secret-value" not in repr((events, sink.mock_calls))
    launch.assert_called_once()
