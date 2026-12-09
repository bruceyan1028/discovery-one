from __future__ import annotations

import sqlite3

from app.config import Settings
from app.pipeline.mirror import clean_url, content_type_of, mirror_prod_signals, platform_of
from app.util import now_ms


def _upstream(tmp_path, rows: list[tuple], sources: list[tuple]) -> str:
    path = tmp_path / "prod.db"
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE signals (signal_id TEXT, source_id TEXT, title TEXT, url TEXT, "
        "published_at INTEGER, summary TEXT, content_type TEXT, signal_format TEXT)"
    )
    conn.execute(
        "CREATE TABLE sources (source_id TEXT, name TEXT, endpoint TEXT, "
        "fetch_method TEXT, priority TEXT, dimension TEXT)"
    )
    conn.executemany("INSERT INTO signals VALUES (?,?,?,?,?,?,?,?)", rows)
    conn.executemany("INSERT INTO sources VALUES (?,?,?,?,?,?)", sources)
    conn.commit()
    conn.close()
    return f"sqlite:///{path}"


def _signal(signal_id, source_id, title, url="", summary="", fmt=None, ctype=None, published=None):
    return (
        signal_id,
        source_id,
        title,
        url,
        published if published is not None else now_ms() - 3600_000,
        summary,
        ctype,
        fmt,
    )


def test_platform_and_content_type_mapping():
    assert platform_of({"source_id": "hackernews-firebase"}, {"fetch_method": "HackerNews"}) == "hn"
    assert platform_of({"source_id": "discovery-one-xhs-a"}, {"fetch_method": "RSS"}) == "xhs"
    assert platform_of({"source_id": "x-a"}, {"fetch_method": "Social"}) == "x"
    assert platform_of({"source_id": "p-a", "signal_format": "论文"}, {}) == "paper"

    assert content_type_of({"signal_format": "论文"}, "paper") == "paper"
    assert content_type_of({"signal_format": "播客"}, "podcast") == "podcast"
    assert content_type_of({"content_type": None}, "hn") == "article"


def test_clean_url_repairs_arxiv_and_drops_title_urls():
    summary = "arXiv:2612.08844v1 Announce Type: new Abstract: ..."
    assert clean_url("Some paper title", "Some paper title", summary) == "https://arxiv.org/abs/2612.08844"
    assert clean_url("https://example.com/a", "Title", "") == "https://example.com/a"
    assert clean_url("Title", "Title", "no id") == ""


def test_mirror_copies_metadata_without_body(settings, db, tmp_path):
    upstream = _upstream(
        tmp_path,
        [
            _signal("s-hn", "hackernews-firebase", "An LLM benchmark", "https://example.com/hn", "story text", ctype=None),
            _signal("s-xhs", "discovery-one-xhs-a", "小红书的模型实测", "https://www.xiaohongshu.com/explore/0123456789abcdef01234567", "笔记正文", fmt="笔记"),
            _signal("s-paper", "arxiv-cs-ai", "A paper title", "A paper title", "arXiv:2612.08844v1 Abstract", fmt="论文"),
            _signal("s-old", "old-src", "Old item", "https://example.com/old", "", published=now_ms() - 30 * 86400000),
        ],
        [
            ("hackernews-firebase", "Hacker News", "https://hacker-news.firebaseio.com/v0", "HackerNews", "P2", "其他"),
            ("discovery-one-xhs-a", "小红书 · A", "https://www.xiaohongshu.com/", "Xhs", "P1", "社交媒体"),
            ("arxiv-cs-ai", "arXiv cs.AI", "https://rss.arxiv.org/rss/cs.AI", "RSS", "P0", "技术研究开源"),
            ("old-src", "Old", "https://example.com/feed", "RSS", "P2", "其他"),
        ],
    )
    settings = Settings(**{**settings.__dict__, "mirror_db_url": upstream, "mirror_lookback_days": 7})
    result = mirror_prod_signals(db, settings)

    assert result["enabled"] is True
    assert result["upstream"] == 3  # the 30-day-old row is outside the window
    assert result["new"] == 3

    rows = {row["source_id"]: row for row in db.query("SELECT * FROM sources")}
    assert rows["hackernews-firebase"]["type"] == "mirror"
    assert '"platform": "hn"' in rows["hackernews-firebase"]["config"]
    assert '"platform": "xhs"' in rows["discovery-one-xhs-a"]["config"]
    assert rows["arxiv-cs-ai"]["tier"] == "official"

    signals = {row["source_id"]: row for row in db.query("SELECT * FROM signals")}
    paper = signals["arxiv-cs-ai"]
    assert paper["url"] == "https://arxiv.org/abs/2612.08844"
    assert paper["body"] is None or paper["body"] == ""
    assert paper["content_type"] == "paper"

    # the note text is carried as the summary; body extraction stays local
    assert signals["discovery-one-xhs-a"]["summary"] == "笔记正文"

    again = mirror_prod_signals(db, settings)
    assert again["new"] == 0
    assert again["duplicate"] == 3
    assert db.query_one("SELECT COUNT(*) AS n FROM signals")["n"] == 3


def test_mirror_without_url_is_a_noop(settings, db):
    assert mirror_prod_signals(db, settings) == {
        "enabled": False,
        "reason": "MIRROR_DB_URL/MIRROR_FROM_MYSQL 未配置",
    }
