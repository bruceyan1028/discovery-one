"""Explicit, content-free LangSmith runs for Discovery One Q&A.

Keep the parent on the turn, not in a ContextVar. An SSE generator may be
advanced or closed on different worker threads. Never auto-trace its arguments.
"""
from __future__ import annotations

import logging
import os
from datetime import datetime, timezone
from functools import lru_cache
from uuid import uuid4

log = logging.getLogger(__name__)
DEFAULT_PROJECT = "discovery-one-github"


def include_usage() -> bool:
    """Some compatible gateways reject stream_options. Only request it on opt-in."""
    return os.getenv("DISCOVERY_STREAM_USAGE", "").strip().lower() in {"1", "true"}


@lru_cache(maxsize=1)
def _sdk(key, endpoint, workspace):
    from langsmith import Client

    return Client(
        api_key=key,
        api_url=endpoint or None,
        workspace_id=workspace or None,
        auto_batch_tracing=True,
        omit_traced_runtime_info=True,
        timeout_ms=(2000, 5000),
    )


def _client():
    if os.getenv("LANGSMITH_TRACING", "").strip().lower() not in {"1", "true"}:
        return None
    key = os.getenv("LANGSMITH_API_KEY", "").strip()
    if not key:
        return None
    return _sdk(key, os.getenv("LANGSMITH_ENDPOINT", "").strip(), os.getenv("LANGSMITH_WORKSPACE_ID", "").strip())


def _metrics(values):
    # Only counters/flags. In particular, do not serialize prompts, tool payloads,
    # models, endpoint URLs, user IDs, provider error messages or tracebacks.
    return {k: v for k, v in values.items() if type(v) in (int, bool) and 0 <= v < 2**63}


class Span:
    """A disabled span has an empty ID. SDK failures must never interrupt an answer."""

    def __init__(self, client=None, *, name="", kind="chain", parent=None, inputs=None):
        self.id = ""
        self._client = client
        self._outputs = {}
        self._events = []
        self._error = None
        if client is None:
            return
        now = datetime.now(timezone.utc)
        run_id = str(uuid4())
        order = now.strftime("%Y%m%dT%H%M%S%fZ") + run_id
        self._parent_id = parent.id if parent else None
        self._trace_id = parent._trace_id if parent else run_id
        self._order = f"{parent._order}.{order}" if parent else order
        self._project = parent._project if parent else os.getenv("LANGSMITH_PROJECT", "").strip() or DEFAULT_PROJECT
        try:
            client.create_run(
                name=name,
                run_type=kind,
                inputs=_metrics(inputs or {}),
                project_name=self._project,
                id=run_id,
                trace_id=self._trace_id,
                parent_run_id=self._parent_id,
                start_time=now,
                dotted_order=self._order,
            )
            self.id = run_id
        except Exception:
            log.warning("LangSmith could not start a span")

    def span(self, name, kind="chain", **metrics):
        """Pass a fixed step label or an allowlisted tool name, never model text."""
        return Span(self._client if self.id else None, name=name, kind=kind, parent=self, inputs=metrics)

    def record(self, **metrics):
        self._outputs.update(_metrics(metrics))

    def fail(self):
        self._error = "step_failed"

    def token(self):
        if self.id and not self._events:
            self._events.append({"name": "new_token", "time": datetime.now(timezone.utc).isoformat()})

    def usage(self, data):
        if not self.id or not isinstance(data, dict):
            return
        counts = _metrics({
            "input_tokens": data.get("prompt_tokens", data.get("input_tokens")),
            "output_tokens": data.get("completion_tokens", data.get("output_tokens")),
            "total_tokens": data.get("total_tokens"),
        })
        counts = {k: v for k, v in counts.items() if type(v) is int}
        if "input_tokens" in counts and "output_tokens" in counts:
            counts.setdefault("total_tokens", counts["input_tokens"] + counts["output_tokens"])
        if counts:
            self._outputs["usage_metadata"] = counts

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        if not self.id:
            return
        cancelled = isinstance(exc, (GeneratorExit, BrokenPipeError, ConnectionResetError))
        if exc_type and not cancelled:
            self.fail()
        try:
            self._client.update_run(
                self.id,
                parent_run_id=self._parent_id,
                trace_id=self._trace_id,
                dotted_order=self._order,
                end_time=datetime.now(timezone.utc),
                outputs=self._outputs,
                events=self._events or None,
                error=self._error,
                status="cancelled" if cancelled else None,
            )
        except Exception:
            log.warning("LangSmith could not finish a span")


def turn(mode, *, enabled=True, **metrics):
    if mode not in ("chat", "research", "attachment", "check"):
        mode = "invalid"
    try:
        client = _client() if enabled else None
    except Exception:
        log.warning("LangSmith unavailable, continuing without tracing")
        client = None
    return Span(client, name=f"discovery.{mode}", inputs=metrics)
