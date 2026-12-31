"""Prepare only static public reading files. Never log the feed or the response body."""

import gzip
import hashlib
import html
import http.client
import io
import json
import os
import re
import sys
import time
from pathlib import Path
from urllib.parse import unquote, urlsplit

from scripts.pages_archive import split_feeds
from scripts.pages_privacy import check, protect

BOARDS = {"dashboard": "dashboard", "industry": "industry", "software": "products", "hardware": "hardware"}
MAX_BYTES = 128 * 1024 * 1024
MAX_COMPRESSED = 32 * 1024 * 1024
PRIVATE = re.compile(
    r"/(?:api/workbench|workbench/ai|api/auth|api/pipeline|api/source-assets)/|"
    r"\bdo1_[\w-]{40,}|\bBearer\s+[\w.=-]{16,}|"
    # 本机/内网地址只有以 URL 形式（带协议或 //）出现才算泄漏；文章正文里
    # “打开 localhost:8000”这类操作说明是公开内容，不能拦下整份 edition。
    r"(?:[a-z][\w+.-]*:)?//(?:localhost|127\.0\.0\.1|192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+)(?=[:/])|"
    r"[?&](?:[\w-]*signature|token|access_token|api_key|x-amz-credential|x-goog-credential)=",
    re.I,
)


def fetch(url, key, *, attempts=3, delay=10.0):
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username or not key:
        raise ValueError("invalid feed configuration")
    path = parts.path + ("?" + parts.query if parts.query else "")
    for attempt in range(attempts):
        conn = http.client.HTTPSConnection(parts.hostname, parts.port, timeout=120)
        try:
            conn.request("GET", path, headers={"Authorization": "Bearer " + key})
            response = conn.getresponse()
            if response.status != 200 or response.getheader("Content-Type", "").split(";")[0] != "application/gzip":
                raise ValueError("unexpected feed response")
            body = response.read(MAX_COMPRESSED + 1)
            if len(body) > MAX_COMPRESSED:
                raise ValueError("oversized feed")
            return body
        except (OSError, http.client.HTTPException):
            # A waking runner resolves DNS a moment late; retry before failing the job.
            if attempt + 1 >= attempts:
                raise
            time.sleep(delay * (attempt + 1))
        finally:
            conn.close()


def inspect(text, host, key):
    scope = ".".join(host.lower().split(".")[-2:])
    for _ in range(4):
        if scope in text.lower() or key in text or PRIVATE.search(text):
            raise ValueError("non-public content")
        decoded = unquote(html.unescape(text))
        if decoded == text:
            return
        text = decoded


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def publish(blob, target, host, key):
    with gzip.GzipFile(fileobj=io.BytesIO(blob)) as stream:
        content = stream.read(MAX_BYTES + 1)
    if len(content) > MAX_BYTES:
        raise ValueError("oversized edition")
    records = {}
    views = {}
    history = {}
    for line in content.splitlines():
        kind, value = json.loads(line)
        check(value)
        if "done" in records:
            raise ValueError("trailing records")
        if kind == "reader" and value["id"] not in views:
            views[value["id"]] = value["view"]
        elif kind == "daily":
            day = value.get("date")
            if not isinstance(day, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) or day in history:
                raise ValueError("unexpected daily record")
            if not isinstance(value.get("top"), list):
                raise ValueError("unexpected daily record")
            history[day] = value
        elif kind in {*BOARDS, "snapshot", "done"} and kind not in records:
            records[kind] = value
        else:
            raise ValueError("unexpected record")
    snap = records["snapshot"]
    if set(snap) != {"schema", "version", "generated_at", "snapshot_date", "channels", "daily", "articles"}:
        raise ValueError("unexpected index fields")
    cards, daily, channels = snap["articles"], snap["daily"], snap["channels"]
    if (snap["schema"] != "discovery-one.snapshot" or records["done"] != len(cards)
            or not daily["top"] or set(views) != {a["id"] for a in cards}):
        raise ValueError("incomplete edition")
    data = target / "data"
    data.mkdir()
    ids = {}
    for card in cards:
        old = card["id"]
        if urlsplit(card["url"]).scheme not in ("http", "https"):
            raise ValueError("missing public URL")
        public = hashlib.sha256((card["cat"] + "\n" + card["url"] + "\n" + old).encode()).hexdigest()[:32]
        ids[old] = public
        card.update(id=public, unread=True)
        view = views[old]
        if not view.get("kind") or not isinstance(view.get("toc"), list):
            raise ValueError("invalid reader")
        view.pop("readerSource", None)
        save(data / "live-views" / (public + ".json"), {"id": public, "view": view})
    for ch in channels:
        ch.update(on=True, subs=0, items=[ids[x] for x in ch["items"] if x in ids])
    for section in ("top", "hot"):
        daily[section] = [dict(item, id=ids[item["id"]]) for item in daily[section] if item["id"] in ids]
    if not daily["top"]:
        raise ValueError("missing daily stories")
    daily["stocks"] = []
    snap["sources"] = {"groups": []}
    snap["counts"] = dict(signals=len(cards), channels=len(channels), sources=len({a["source"] for a in cards}))
    split_feeds(snap, data / "articles")
    save(data / "discovery-one.json", snap)
    for day, board in sorted(history.items()):
        items = []
        for item in board["top"]:
            if not isinstance(item, dict):
                raise ValueError("invalid daily item")
            old = item.get("id")
            public = ids.get(old, "") if isinstance(old, str) else ""
            if not public and not (isinstance(item.get("url"), str) and item["url"]):
                raise ValueError("unresolved daily story reference")
            items.append(dict(item, id=public))
        save(data / "daily" / (day + ".json"), {
            "date": day,
            "count": board.get("count") if isinstance(board.get("count"), int) else len(items),
            "source": board.get("source") if isinstance(board.get("source"), str) else "",
            "title": board.get("title") if isinstance(board.get("title"), str) else "",
            "intro": board.get("intro") if isinstance(board.get("intro"), str) else "",
            "top": items,
        })
    for kind, name in BOARDS.items():
        board = records[kind]
        if not board.get({"dashboard": "leaderboard", "industry": "benchmarks"}.get(kind, "products")):
            raise ValueError("empty board")
        save(data / "boards" / (name + ".json"), board)
    (target / "app").mkdir()
    (target / "app/index.html").write_text('<!doctype html><meta http-equiv="refresh" content="0; url=../">')
    validate(target, host, key)


def validate(target, host=None, key=None):
    protect(target)
    for file in target.rglob("*"):
        if file.suffix in {".json", ".js", ".css", ".html", ".svg", ".txt"}:
            text = file.read_text(encoding="utf-8")
            if file.suffix == ".js" and re.search(r'/api/(?:account|workbench|auth|pipeline|source-assets)|discovery-one.adminToken|/data/live-boards', text):
                raise ValueError("unexpected client integration")
            if host and key:
                inspect(text, host, key)


if __name__ == "__main__":
    if sys.argv[1] == "--validate":
        validate(Path(sys.argv[2]))
        sys.exit(0)
    try:
        url = os.environ["READER_FEED_URL"].strip()
        key = os.environ["READER_FEED_KEY"].strip()
        publish(fetch(url, key), Path(sys.argv[1]), urlsplit(url).hostname, key)
    except Exception as exc:
        sys.exit(f"Reading edition unavailable ({type(exc).__name__}). Previous publication retained.")
