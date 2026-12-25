import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from uuid import uuid4

from app import local_agents as agents
from app import native_sessions as sessions

ORIGIN = "https://workspace.example.org"


def encode(*items):
    return "\n".join(json.dumps(item) for item in items).encode()


class NativeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        home = patch.object(Path, "home", return_value=self.root)
        home.start()
        self.addCleanup(home.stop)
        self.session_id = str(uuid4())

    def launch(self, provider, **options):
        with tempfile.TemporaryDirectory() as tmp, patch.object(agents.subprocess, "Popen") as run:
            agents._launch(provider, "/cli", Path(tmp), **options)
            self.assertNotIn("ANTHROPIC_API_KEY", run.call_args.kwargs["env"])
            self.assertNotIn("OPENAI_API_KEY", run.call_args.kwargs["env"])
            return run.call_args.args[0]

    def test_prompting_and_native_tools_are_available_only_during_real_turns(self):
        claude = self.launch("claude")
        self.assertIn("--append-system-prompt", claude)
        self.assertNotIn("--system-prompt", claude)
        self.assertIn("WebSearch,WebFetch", claude)
        self.assertIn("--strict-mcp-config", claude)
        self.assertIn("--restricted", claude)
        self.assertIn("dontAsk", claude)
        self.assertNotIn("--no-session-persistence", claude)
        self.assertNotIn("Bash", str(claude))
        self.assertIn("--no-session-persistence", self.launch("claude", verify=True))
        self.assertNotIn("WebSearch,WebFetch", self.launch("claude", web=False))
        self.assertNotIn("--mcp-config", self.launch("claude", catalog=True))
        self.assertNotIn("--mcp-config", self.launch("claude", web=False))
        self.assertIn("--ephemeral", self.launch("codex", verify=True))
        self.assertIn("disabled", self.launch("codex", web=False))
        self.assertIn("live", self.launch("codex"))
        self.assertNotIn("--ephemeral", self.launch("codex"))
        self.assertIn("read-only", self.launch("codex"))
        resumed = self.launch("codex", resume=self.session_id)
        self.assertEqual(resumed[-3:], ["resume", self.session_id, "-"])
        self.assertNotIn("--no-subagents", resumed)
        self.assertIn("--resume", self.launch("claude", resume=self.session_id))

    def test_only_successful_local_bindings_resume_and_deletion_is_respected(self):
        self.assertIsNone(sessions.remember("claude", ORIGIN, self.session_id))
        path = sessions.claude_project() / (self.session_id + ".jsonl")
        path.touch()
        native = sessions.remember("claude", ORIGIN, self.session_id)
        token = native["resume_token"]
        self.assertEqual(sessions.resolve("claude", ORIGIN, token), self.session_id)
        self.assertIsNone(sessions.resolve("claude", ORIGIN, self.session_id))
        self.assertIsNone(sessions.resolve("claude", ORIGIN, "../../secrets"))
        self.assertIsNone(sessions.resolve("claude", "https://other.example.org", token))
        self.assertIsNone(sessions.resolve("codex", ORIGIN, token))
        path.unlink()
        self.assertIsNone(sessions.resolve("claude", ORIGIN, token))

    def test_codex_distinguishes_code_mode_wrapper_from_search_and_shell(self):
        output = encode(
            {"type": "thread.started", "thread_id": self.session_id},
            {"type": "item.completed", "item": {"type": "tool_call", "tool": "exec"}},
            {"type": "item.completed", "item": {"type": "web_search", "query": "secret"}},
            {"type": "item.completed", "item": {"type": "agent_message", "text": "answer"}},
            {"type": "turn.completed"},
        )
        self.assertEqual(agents._parse("codex", output, Mock()), ("answer", self.session_id, ["web_search"]))
        with self.assertRaises(agents._AgentFailure):
            agents._parse("codex", output.replace(b"web_search", b"command_execution"), Mock())

    def test_native_followup_does_not_replay_history_or_leak_raw_cli_data(self):
        prompts = []

        def invoke(agent, binary, prompt, **options):
            prompts.append((prompt.decode(), options))
            (sessions.claude_project() / (self.session_id + ".jsonl")).touch()
            yield None
            return encode(
                {"type": "assistant", "message": {"content": [
                    {"type": "tool_use", "name": agents._EXA_TOOL, "input": {"query": "private"}}]}},
                {"type": "result", "session_id": self.session_id, "result": "ok", "subtype": "success"},
            )

        with patch.object(agents, "_invoke", side_effect=invoke):
            def turn(**options):
                body = agents.AgentRequest(agent="claude", question="next", history=[
                    {"question": "first", "answer": "previous answer"}], **options)
                frames = list(agents.sse(None, None, body, "binary", origin=ORIGIN, signals=[]))
                self.assertNotIn("private", str(frames))
                return json.loads(frames[-1][6:])

            first = turn()
            second = turn(resume_token=first["native"]["resume_token"])
            self.assertEqual(first["native"], second["native"])
            self.assertEqual(second["tools"], ["web_search"])
            self.assertIn("previous answer", prompts[0][0])
            self.assertNotIn("signals", prompts[0][0])
            self.assertEqual(prompts[1][0], "next")
            self.assertEqual(prompts[1][1]["resume"], self.session_id)
            self.assertTrue(prompts[1][1]["web"])
