"""Trace contracts, including the real SDK serializer without outgoing requests."""

import json
import os
import unittest
from unittest.mock import Mock, patch

from langsmith import Client

from app import agent_trace as trace


class AgentTraceTest(unittest.TestCase):
    def test_no_sdk_without_enable_and_key(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(trace, "_sdk") as sdk:
            for settings in ({"LANGSMITH_TRACING": "true"}, {"LANGSMITH_API_KEY": "test"}):
                with patch.dict(os.environ, settings), trace.turn("chat") as run:
                    self.assertEqual(run.id, "")
                    with run.span("context") as step:
                        self.assertFalse(step.id)
            sdk.assert_not_called()

    def test_environment_and_explicit_offline_override(self):
        env = {
            "LANGSMITH_API_KEY": "example",
            "LANGSMITH_ENDPOINT": "https://example.invalid",
            "LANGSMITH_WORKSPACE_ID": "workspace",
            "LANGSMITH_TRACING": "true",
            "LANGSMITH_PROJECT": "qa-example",
        }
        with patch.dict(os.environ, env), patch.object(trace, "_sdk") as sdk:
            with trace.turn("chat", enabled=False):
                pass
            sdk.assert_not_called()
            with trace.turn("chat"):
                pass
            sdk.assert_called_once_with("example", "https://example.invalid", "workspace")
            self.assertEqual(sdk.return_value.create_run.call_args.kwargs["project_name"], "qa-example")

    def test_real_sdk_serialization_and_no_text(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(Client, "request_with_retries") as send:
            client = Client(
                api_url="http://127.0.0.1:1", api_key="test",
                auto_batch_tracing=False, omit_traced_runtime_info=True,
            )
            with patch.object(trace, "_client", return_value=client), trace.turn("chat", raw="private") as root:
                with root.span("chat.model", "llm", attempt=1, headers={"authorization": "private"}) as step:
                    step.token()
                    step.token()
                    step.usage({"prompt_tokens": 9, "completion_tokens": 6, "raw": "private"})
                    step.record(text="private", ok=True)
            payloads = [json.loads(call.kwargs["request_kwargs"]["data"]) for call in send.call_args_list]
        start, model, result, end = payloads
        self.assertEqual(start["session_name"], trace.DEFAULT_PROJECT)
        self.assertEqual(start["id"], end["id"])
        self.assertEqual(model["parent_run_id"], start["id"])
        self.assertTrue(model["dotted_order"].startswith(start["dotted_order"] + "."))
        self.assertEqual(result["dotted_order"], model["dotted_order"])
        self.assertTrue(all(row["trace_id"] == root.id for row in payloads))
        self.assertEqual(len(result["events"]), 1)
        self.assertEqual(result["outputs"]["usage_metadata"], {
            "input_tokens": 9, "output_tokens": 6, "total_tokens": 15,
        })
        self.assertNotIn("private", repr(payloads))

    def test_errors_do_not_leak_or_mask_original_failure(self):
        client = Mock()
        with patch.object(trace, "_client", return_value=client):
            with self.assertRaisesRegex(ValueError, "private"), trace.turn("research"):
                raise ValueError("private")
            self.assertNotIn("private", repr(client.mock_calls))
            self.assertTrue(client.update_run.call_args.kwargs["error"])
            client.update_run.side_effect = RuntimeError("private")
            with self.assertRaisesRegex(ValueError, "original"), trace.turn("chat"):
                raise ValueError("original")
            client.create_run.side_effect = RuntimeError("private")
            with trace.turn("chat") as run, run.span("context") as step:
                self.assertFalse(run.id or step.id)
        with patch.object(trace, "_client", side_effect=ImportError), trace.turn("chat") as run:
            self.assertFalse(run.id)
