"""Read-only local LangGraph monitor. Run with python -m scripts.graph_monitor."""

import argparse
import json
import re
from datetime import UTC, datetime
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from uuid import UUID

HOST = "127.0.0.1"
NODES = {
    "research": ("scope", "plan", "search", "select", "read", "report", "citations"),
    "chat": ("chat_model", "chat_tools"),
}
PAGE = Path(__file__).with_suffix(".html")


def timestamp(value):
    try:
        stamp = datetime.fromisoformat(value)
        return stamp.astimezone(UTC).isoformat(timespec="milliseconds") if stamp.tzinfo else None
    except (TypeError, ValueError, OverflowError):
        return None


def query(port, path, fields):
    # HTTPConnection does not follow redirects or read environment proxy settings.
    client = HTTPConnection(HOST, port, timeout=3)
    try:
        client.request("POST", path, json.dumps(fields), {"Content-Type": "application/json"})
        response = client.getresponse()
        if response.status != 200:
            raise ValueError("Graph server unavailable")
        rows = json.loads(response.read(2_000_000))
        if not isinstance(rows, list):
            raise ValueError("Unexpected response")
        return [row for row in rows if isinstance(row, dict)]
    finally:
        client.close()


def threads(port):
    items = []
    for graph in NODES:
        rows = query(
            port,
            "/threads/search",
            {
                "metadata": {"discovery_graph": graph},
                "limit": 15,
                "sort_by": "updated_at",
                "sort_order": "desc",
                "select": ["thread_id", "metadata", "status", "updated_at"],
            },
        )
        for row in rows:
            meta = row.get("metadata")
            if not isinstance(meta, dict) or meta.get("discovery_graph") != graph:
                continue
            try:
                uid = str(UUID(str(row.get("thread_id"))))
            except ValueError:
                continue
            status = meta.get("discovery_status")
            if status not in ("running", "complete", "cancelled", "failed"):
                status = {"busy": "running", "interrupted": "running", "error": "failed"}.get(
                    row.get("status"), "idle"
                )
            items.append(
                {"id": uid, "graph": graph, "status": status, "at": timestamp(row.get("updated_at"))}
            )
    return sorted(items, key=lambda row: row["at"] or "", reverse=True)


def checkpoint_node(state, graph):
    allowed = NODES[graph]
    for task in [*(state.get("tasks") or []), state]:
        if not isinstance(task, dict):
            continue
        for interrupt in task.get("interrupts") or []:
            if isinstance(interrupt, dict) and interrupt.get("value") in allowed:
                return interrupt["value"]
    upcoming = state.get("next")
    if isinstance(upcoming, list) and upcoming and upcoming[0] in allowed:
        return upcoming[0]
    return None


def snapshot(port, selected=None):
    recent = threads(port)
    current = next((t for t in recent if t["id"] == selected), None) if selected else next(iter(recent), None)
    result = {"threads": recent, "selected": None, "current": None, "history": []}
    if current is None:
        return result
    uid, graph = current["id"], current["graph"]
    result["selected"] = uid
    # A retry creates a new task for the same model node. Deduplicate repeated
    # snapshots of one task without discarding retry or tool-loop visits.
    rows = query(
        port,
        f"/threads/{uid}/history",
        {
            "limit": 100,
            "select": ["tasks", "next", "interrupts", "created_at"],
        },
    )
    if rows and current["status"] == "running":
        result["current"] = checkpoint_node(rows[0], graph)
    history = result["history"]
    previous = None
    for row in reversed(rows):
        node = checkpoint_node(row, graph)
        task = next((t.get("id") for t in row.get("tasks") or [] if isinstance(t, dict)), None)
        if node and (node, task) != previous:
            history.append({"node": node, "at": timestamp(row.get("created_at"))})
            previous = (node, task)
    return result


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_error(self, code, *args):
        self.reply(code)

    def reply(self, status, body=b"", mime="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'unsafe-inline'; "
            "style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'",
        )
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        port = self.server.server_port
        if self.headers.get("Host") not in (f"{HOST}:{port}", f"localhost:{port}"):
            return self.reply(403)
        if self.path == "/":
            page = PAGE.read_text(encoding="utf-8").replace("__GRAPH_PORT__", str(self.server.graph_port))
            return self.reply(200, page.encode(), "text/html")
        match = re.fullmatch(r"/api/threads(?:/([a-f0-9-]{36}))?", self.path)
        if not match:
            return self.reply(404)
        try:
            data = snapshot(self.server.graph_port, match[1])
        except (OSError, HTTPException, ValueError, TypeError):
            return self.reply(502)
        self.reply(200, json.dumps(data).encode())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=18657)
    parser.add_argument("--graph-port", type=int, default=18656)
    args = parser.parse_args()
    if not (0 < args.port <= 65535 and 0 < args.graph_port <= 65535 and args.port != args.graph_port):
        parser.error("Choose two distinct ports between 1 and 65535")
    with ThreadingHTTPServer((HOST, args.port), Handler) as server:
        server.graph_port = args.graph_port
        print(f"Graph monitor http://{HOST}:{args.port}/", flush=True)
        server.serve_forever()
