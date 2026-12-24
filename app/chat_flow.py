"""LangGraph chat routing. Only fixed control signals enter graph checkpoints."""

from __future__ import annotations

from functools import partial
from time import monotonic
from typing import TypedDict


class _State(TypedDict):
    decision: str


def _request_stage(state: _State, *, name: str) -> _State:
    from langgraph.types import interrupt

    # LangGraph re-enters this node on resume. The SSE driver owns all model
    # and tool I/O so replaying the node cannot repeat a request.
    return {"decision": interrupt(name)}


def _decision(state: _State) -> str:
    return state["decision"]


def build_graph(*, studio=False):
    from langgraph.checkpoint.memory import InMemorySaver
    from langgraph.graph import END, START, StateGraph

    graph = StateGraph(_State)
    for name in ("chat_model", "chat_tools"):
        graph.add_node(name, partial(_request_stage, name=name))
    graph.add_edge(START, "chat_model")
    graph.add_conditional_edges(
        "chat_model", _decision, {"tools": "chat_tools", "retry": "chat_model", "done": END}
    )
    graph.add_edge("chat_tools", "chat_model")
    return graph.compile() if studio else graph.compile(checkpointer=InMemorySaver())


def execute(run, model, tools):
    """Forward progress and provider events, timing each visit to a repeated node."""
    from . import graph_driver
    from .research_harness import HarnessError

    stages = {"chat_model": model, "chat_tools": tools}
    nodes, durations = [], []

    def workflow():
        # Earlier frames must not change as more nodes are visited.
        return {"engine": "langgraph", "nodes": nodes.copy(), "durations_ms": durations.copy()}

    def stage(name):
        if name not in stages:
            raise HarnessError("未知的对话步骤")
        nodes.append(name)
        with run.span(f"workflow.{name}", index=len(nodes) - 1) as step:
            yield {"type": "workflow", **workflow()}
            started = monotonic()
            decision = yield from stages[name](step)
            durations.append(round((monotonic() - started) * 1000))
            step.record(duration_ms=durations[-1])
            return decision

    run.record(langgraph=True)
    try:
        final = yield from graph_driver.drive(build_graph(), "chat", {"decision": "start"}, stage, run.id)
        if final != "done":
            raise HarnessError("对话流程未完成，请重试")
        return workflow()
    finally:
        run.record(workflow_nodes=len(nodes))
