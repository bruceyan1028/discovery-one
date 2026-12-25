"""Guard the boundary between per-turn private data and graph checkpoints."""

import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from langsmith import tracing_context
from langsmith.utils import tracing_is_enabled

from app import agent_trace, research_flow


class _Turn:
    def __init__(self, scoped):
        self.trace = agent_trace.Span()
        self.scoped = scoped
        self.answer = "private-answer"
        self.question = "private-input"

    def stage_scope(self):
        return self.scoped

    def stage_plan(self):
        yield {"type": "step", "label": "private-plan"}

    def stage_search(self):
        return False

    def stage_read(self):
        yield {"type": "step", "label": "private-document"}

    def stage_report(self):
        yield {"type": "delta", "text": self.answer}

    def stage_citations(self):
        pass


class GraphIsolationTest(unittest.TestCase):
    def test_interleaved_streams_switch_workers_without_sharing_state_or_automatic_traces(self):
        graphs = []
        original = research_flow.build_graph

        def capture():
            graph = original()
            graphs.append(graph)
            invoke = graph.invoke

            def checked(request, config, **kwargs):
                self.assertIs(tracing_is_enabled(), False)
                self.assertNotIn("private-", repr((request, config)))
                return invoke(request, config, **kwargs)

            graph.invoke = checked
            return graph

        def advance(stream):
            with tracing_context(enabled="local"):
                event = next(stream, None)
                self.assertEqual(tracing_is_enabled(), "local")
                return event

        turns = [_Turn(False), _Turn(True)]
        streams = [research_flow.execute(turn, "langgraph") for turn in turns]
        with patch.object(research_flow, "build_graph", capture), ThreadPoolExecutor(1) as worker:
            while streams:
                for stream in streams.copy():
                    if advance(stream) is None or worker.submit(advance, stream).result() is None:
                        streams.remove(stream)

        self.assertEqual(turns[0].workflow["nodes"], ["scope", "plan", "search", "report", "citations"])
        self.assertEqual(turns[1].workflow["nodes"], ["scope", "read", "report", "citations"])
        self.assertIsNot(graphs[0].checkpointer, graphs[1].checkpointer)
        for graph in graphs:
            checkpoints = list(graph.checkpointer.list(None))
            self.assertTrue(checkpoints)
            self.assertNotIn("private-", repr(checkpoints))
