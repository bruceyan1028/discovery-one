from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_mcp_stdio_entrypoint(settings, seeded_db):
    payload = (
        "\n".join(
            [
                json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}),
                json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
            ]
        )
        + "\n"
    )
    env = {
        **os.environ,
        "DB_URL": settings.db_url,
        "DEMO_MODE": "0",
        "SITE_DIR": str(settings.site_dir),
        "DATA_DIR": str(settings.data_dir),
    }
    proc = subprocess.run(
        [sys.executable, "-m", "app.mcp_server"],
        input=payload,
        text=True,
        capture_output=True,
        cwd=ROOT,
        env=env,
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    lines = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
    assert len(lines) == 2
    assert lines[0]["result"]["serverInfo"]["name"] == "discovery-lite"
    assert {tool["name"] for tool in lines[1]["result"]["tools"]} >= {"search_signals", "get_signal"}
