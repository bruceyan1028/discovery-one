"""Two schedulers for the same streaming research stages."""

from __future__ import annotations

from contextlib import nullcontext
from functools import partial
from inspect import isgenerator
from time import monotonic
from typing import TypedDict
from uuid import uuid4


class _State(TypedDict):
    # Only a routing decision crosses the checkpoint boundary.
    decision: bool


def _decision(state: _State) -> bool:
    return state["decision"]


def _request_stage(state: _State, *, name: str) -> _State:
    from langgraph.types import interrupt

    # Resuming replays the node from its beginning. All side effects, including
    # model calls, therefore live in the SSE driver and execute exactly once.
    return {"decision": interrupt(name)}


def build_graph():
    """Create a private, in-memory control graph for one turn."""
    from langgraph.checkpoint.memory import InMemorySaver
    from langgraph.graph import END, START, StateGraph

    graph = StateGraph(_State)
    for name in ("scope", "plan", "search", "select", "read", "report", "citations"):
        graph.add_node(name, partial(_request_stage, name=name))
    graph.add_edge(START, "scope")
    graph.add_conditional_edges("scope", _decision, {True: "read", False: "plan"})
    graph.add_edge("plan", "search")
    graph.add_conditional_edges("search", _decision, {True: "select", False: END})
    graph.add_conditional_edges("select", _decision, {True: "read", False: END})
    graph.add_edge("read", "report")
    graph.add_edge("report", "citations")
    graph.add_edge("citations", END)
    return graph.compile(checkpointer=InMemorySaver())


def _stage(run, name):
    workflow = run.workflow
    workflow["nodes"].append(name)
    graph = workflow["engine"] == "langgraph"
    root = run.trace
    with (root.span(f"workflow.{name}") if graph else nullcontext(root)) as step:
        try:
            run.trace = step
            if graph:
                yield {"type": "workflow", "engine": "langgraph", "nodes": list(workflow["nodes"])}
            started = monotonic()
            result = getattr(run, f"stage_{name}")()
            if isgenerator(result):
                result = yield from result
            workflow["elapsed_ms"][name] = round((monotonic() - started) * 1000)
            if graph and isinstance(result, bool):
                step.record(decision=result)
            return result
        finally:
            run.trace = root


def _langgraph(run):
    from langgraph.types import Command
    from langsmith import tracing_context

    graph = build_graph()
    config = {"configurable": {"thread_id": str(uuid4())}}
    request = {"decision": False}
    while True:
        # Disable automatic SDK instrumentation for the duration of this call
        # only. An SSE consumer may resume the generator on another thread.
        with tracing_context(enabled=False):
            output = graph.invoke(request, config, version="v2")
        if not output.interrupts:
            return
        (pending,) = output.interrupts
        decision = yield from _stage(run, pending.value)
        request = Command(resume=bool(decision))


def _native(run):
    exclusive = yield from _stage(run, "scope")
    if not exclusive:
        yield from _stage(run, "plan")
        if not (yield from _stage(run, "search")):
            return
        if not (yield from _stage(run, "select")):
            return
    yield from _stage(run, "read")
    yield from _stage(run, "report")
    yield from _stage(run, "citations")


def execute(run, engine="native"):
    """Return the verified answer while forwarding progress, deltas and close()."""
    if engine not in ("native", "langgraph"):
        raise ValueError("Unknown research engine")
    run.workflow = {"engine": engine, "nodes": [], "elapsed_ms": {}}
    run.trace.record(langgraph=engine == "langgraph")
    if engine == "langgraph":
        yield from _langgraph(run)
    else:
        yield from _native(run)
    run.trace.record(workflow_nodes=len(run.workflow["nodes"]))
    return run.answer
