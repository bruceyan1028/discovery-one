"""Keep native CLI transcripts separate from the workbench and its pairing tokens."""

from __future__ import annotations

import json
import re
from pathlib import Path
from uuid import uuid4

from .research_harness import HarnessError


def _private(path):
    path.mkdir(mode=0o700, exist_ok=True)
    if path.is_symlink() or not path.is_dir():
        raise HarnessError("请检查本机助手的会话目录。")
    return path


def _root():
    return _private(Path.home() / ".discovery-one")


def workspace(provider):
    return _private(_root() / provider)


def claude_project():
    # Claude derives its project folder from the absolute working directory.
    name = re.sub(r"[^A-Za-z0-9]", "-", str(workspace("claude")))
    return _private(_private(_private(Path.home() / ".claude") / "projects") / name)


def codex_home():
    return _private(_root() / "codex-home")


def valid(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", value))


def _exists(provider, session_id):
    if provider == "claude":
        return (claude_project() / f"{session_id}.jsonl").is_file()
    sessions = codex_home() / "sessions"
    return any(sessions.glob(f"*/*/*/rollout-*-{session_id}.jsonl"))


def _binding(token):
    # A random handle maps to an ID only after a successful CLI turn. A page
    # can never pick a native session by supplying a UUID from another project.
    return _private(_root() / "bindings") / token


def resolve(provider, origin, token):
    if not token or not re.fullmatch("[a-f0-9]{32}", token):
        return None
    try:
        data = json.loads(_binding(token).read_text())
        session_id = data["session_id"]
        if (data["provider"] == provider and data["origin"] == origin and valid(session_id)
                and _exists(provider, session_id)):
            return session_id
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def remember(provider, origin, session_id, resume_token=""):
    if not valid(session_id) or not _exists(provider, session_id):
        return None
    if not resume_token:
        resume_token = uuid4().hex
        with _binding(resume_token).open("x") as f:
            json.dump({"provider": provider, "origin": origin, "session_id": session_id}, f)
    return {"session_id": session_id, "resume_token": resume_token}
