"""Advance a private graph, optionally mirroring routing decisions to local Studio."""

from __future__ import annotations

import json
import logging
import os
from http.client import HTTPConnection, HTTPException
from uuid import uuid4

from langgraph.types import Command
from langsmith import tracing_context

log = logging.getLogger(__name__)


class _Studio:
    """Only a UUID and finite routing decisions leave the SSE driver.

    The Studio graph has no tools or model. Its results never drive the app,
    so an unavailable server or an edited thread can't repeat a side effect.
    """

    def __init__(self, graph_id, thread_id):
        self.graph_id = graph_id
        self.thread = f"/threads/{thread_id}"
        self.port = None
        raw = os.getenv("DISCOVERY_STUDIO_PORT", "")
        if not raw:
            return
        if not (raw.isascii() and raw.isdecimal() and len(raw) <= 5 and 0 < int(raw) <= 65535):
            log.warning("Ignoring invalid DISCOVERY_STUDIO_PORT")
            return
        self.port = int(raw)
        self.send(
            "POST",
            "/threads",
            {
                "thread_id": thread_id,
                "graph_id": graph_id,
                "metadata": {"discovery_graph": graph_id, "discovery_status": "running"},
            },
        )

    def send(self, method, path, body):
        if not self.port:
            return
        # Direct loopback only. Never inherit proxy settings, auth or redirects.
        conn = HTTPConnection("127.0.0.1", self.port, timeout=2)
        try:
            conn.request(method, path, json.dumps(body), {"Content-Type": "application/json"})
            with conn.getresponse() as response:
                if not 200 <= response.status < 300:
                    raise HTTPException()
                data = json.loads(response.read(65536))
                if not isinstance(data, dict) or "__error__" in data:
                    raise HTTPException()
        except (OSError, HTTPException, ValueError):
            self.port = None
            log.warning("Local Studio unavailable, continuing with the private graph")
        finally:
            conn.close()

    def advance(self, decision, *, first):
        if not self.port:
            return
        if not (
            type(decision) is bool
            or (isinstance(decision, str) and decision in {"start", "model", "tools", "retry", "done"})
        ):
            self.finish("failed")
            self.port = None
            return
        payload = {"input": {"decision": decision}} if first else {"command": {"resume": decision}}
        self.send("POST", self.thread + "/runs/wait", {"assistant_id": self.graph_id, **payload})

    def finish(self, status):
        self.send("PATCH", self.thread, {"metadata": {"discovery_status": status}})


def drive(graph, graph_id, initial, stage, trace_id):
    """Execute each stage exactly once, keeping I/O outside replayable nodes."""
    thread_id = trace_id or str(uuid4())
    config = {"configurable": {"thread_id": thread_id}}
    studio = _Studio(graph_id, thread_id)
    decision = initial["decision"]
    first = True
    status = "failed"
    try:
        while True:
            # A streaming response may move between workers. Never hold the
            # context manager across a yield or auto-trace application inputs.
            with tracing_context(enabled=False):
                request = initial if first else Command(resume=decision)
                output = graph.invoke(request, config, version="v2")
            studio.advance(decision, first=first)
            if not output.interrupts:
                status = "complete"
                return decision
            (pending,) = output.interrupts
            decision = yield from stage(pending.value)
            first = False
    except (GeneratorExit, BrokenPipeError, ConnectionResetError):
        status = "cancelled"
        raise
    finally:
        studio.finish(status)
