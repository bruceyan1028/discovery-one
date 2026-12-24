"""Offline tests for the read-only projection used by the developer monitor."""

import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from scripts import graph_monitor as monitor

UID = "1b0a80ac-af49-4258-b9db-b049227ad6a4"
OTHER = "1b0a80ac-af49-4258-b9db-b049227ad6a5"
NOW = "2026-01-01T00:00:00+00:00"


def thread(graph, status="running", uid=UID):
    return {
        "thread_id": uid,
        "metadata": {"discovery_graph": graph, "discovery_status": status, "private": "redacted"},
        "values": {"messages": ["redacted"]},
        "updated_at": NOW,
    }


def state(node):
    return {"next": [node], "created_at": NOW, "values": {"question": "redacted"}}


class GraphMonitorTest(unittest.TestCase):
    def test_filters_by_metadata_and_fails_closed_on_unknown_id(self):
        rows = [thread("chat"), thread("foreign"), thread("research", uid="invalid")]
        with patch.object(monitor, "query", side_effect=[rows, [thread("chat")]]) as query:
            result = monitor.snapshot(18656, OTHER)
        self.assertEqual(query.call_count, 2)
        for call, graph in zip(query.call_args_list, ("research", "chat"), strict=True):
            self.assertEqual(call.args[:2], (18656, "/threads/search"))
            self.assertEqual(call.args[2]["metadata"], {"discovery_graph": graph})
            self.assertNotIn("values", call.args[2]["select"])
        self.assertEqual([item["id"] for item in result["threads"]], [UID])
        self.assertIsNone(result["selected"])
        self.assertNotIn("redacted", json.dumps(result))

    def test_chat_loop_preserves_repeat_visits_and_live_interrupt(self):
        latest = {"tasks": [{"interrupts": [{"value": "chat_model", "id": "redacted"}]}], "created_at": NOW}
        rows = [latest, state("chat_tools"), state("chat_tools"), state("chat_model"), state("__start__")]
        with patch.object(monitor, "query", side_effect=[[], [thread("chat")], rows]) as query:
            result = monitor.snapshot(18656)
        self.assertEqual(query.call_args.args[1], f"/threads/{UID}/history")
        self.assertEqual(result["current"], "chat_model")
        self.assertEqual([r["node"] for r in result["history"]], ["chat_model", "chat_tools", "chat_model"])
        self.assertNotIn("redacted", json.dumps(result))

    def test_exclusive_research_and_end_states_have_no_active_node(self):
        for status in ("complete", "cancelled", "failed"):
            rows = [state("citations"), state("report"), state("read"), state("scope")]
            with patch.object(monitor, "query", side_effect=[[thread("research", status)], [], rows]):
                result = monitor.snapshot(18656, UID)
            self.assertEqual(result["threads"][0]["status"], status)
            self.assertIsNone(result["current"])
            self.assertEqual([r["node"] for r in result["history"]], ["scope", "read", "report", "citations"])

    def test_distinct_model_retries_are_retained_without_disclosing_task_ids(self):
        rows = [dict(state("chat_model"), tasks=[{"id": task}]) for task in ("retry", "retry", "first")]
        with patch.object(monitor, "query", side_effect=[[], [thread("chat")], rows]):
            result = monitor.snapshot(18656)
        self.assertEqual([r["node"] for r in result["history"]], ["chat_model", "chat_model"])
        self.assertNotIn("retry", json.dumps(result))

    def test_no_arbitrary_values_survive_the_projection(self):
        item = thread("research", status="redacted")
        item["updated_at"] = "redacted"
        rows = [state("search"), state("chat_model"), state("redacted"), {"next": []}]
        rows[0].update(tasks=[{"interrupts": [{"value": {"secret": "redacted"}}]}], created_at="redacted")
        with patch.object(monitor, "query", side_effect=[[item], [], rows]):
            result = monitor.snapshot(18656)
        self.assertEqual(result["history"], [{"node": "search", "at": None}])
        self.assertEqual(result["threads"][0]["status"], "idle")
        self.assertNotIn("redacted", json.dumps(result))

    def test_local_routes_do_not_proxy_or_disclose_upstream_errors(self):
        handler = monitor.Handler.__new__(monitor.Handler)
        handler.server = SimpleNamespace(server_port=18657, graph_port=18656)
        handler.reply = Mock()
        with patch.object(monitor, "snapshot", side_effect=ValueError("redacted")) as snapshot:
            handler.path = "/api/threads"
            handler.headers = {"Host": "example.org"}
            handler.do_GET()
            handler.reply.assert_called_once_with(403)
            handler.headers = {"Host": "127.0.0.1:18657"}
            for path in ("/api/threads/../../runs", "/api/threads?url=http://example.org", "/.env"):
                handler.path = path
                handler.do_GET()
                handler.reply.assert_called_with(404)
            snapshot.assert_not_called()
            handler.path = "/api/threads"
            handler.do_GET()
            handler.reply.assert_called_with(502)
