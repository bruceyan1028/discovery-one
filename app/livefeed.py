"""Live reads from the production-schema collection database.

In dev the production collectors write ``ai_signal_dev`` while the workbench
serves a snapshot baked at image build time. This module builds the workbench's
daily board and platform feed from the same collected records, so both boards
follow the collection without a rebuild.

The collection's analysis names its scores differently by kind: papers carry
``质量分`` while news carries ``影响分``/``新颖度``/``可行动性``. A board that
reads only ``质量分`` keeps the papers and drops the day's news, so the score
here is one composite across both kinds.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import time
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from threading import Lock
from typing import Any
from urllib.parse import urlsplit

from .audio import unwrap
from .config import Settings
from .covers import image_url
from .json_codec import from_json, to_json
from .reader.community import hacker_news, note_asset, xiaohongshu
from .reader.extract import EXTRACT_REV
from .reader.live_article import article_body, snapshot_body
from .reader.podcast import reading as podcast_reading
from .reader.retention import lost_layout
from .reader.thread import thread_content
from .relevance import STRONG as _STRONG_TERMS
from .util import truncate

log = logging.getLogger("livefeed")

# Explicit cleanup requested for the historical dev cards. The records are
# removed from the dev store, and this guard keeps an older baked snapshot from
# resurrecting them until the next image is rebuilt.
SUPPRESSED_ARTICLE_URLS = frozenset(
    {
        "https://nairametrics.com/2026/12/20/cbn-says-ai-cyber-security-risks-are-raising-demand-for-new-skills-in-financial-sector",
        "https://www.digitalnewsasia.com/digital-economy/malaysia-ranks-ninth-asia-pacific-and-36th-globally-courseras-new-ai-human-skills",
        "https://asean.org/secretary-general-of-asean-delivers-pre-recorded-keynote-remarks-at-the-opening-ceremony-of-the-asean-foundation-model-asean-meeting-east-asia-summit/",
        "https://www.wamda.com/2026/11/ziina-raises-52-million-series-b-growing-recurring-revenue-18-fold",
        "https://www.digitalnewsasia.com/business/young-innovators-across-southeast-asia-and-oceania-turn-community-challenges-technology",
    }
)
SUPPRESSED_ARTICLE_IDS = frozenset(
    {
        "358ea22c-2a17-4e64-a23c-15fb9285c7ff",
        "4f16bb54-8368-439f-81cd-ce4fa7bf297d",
        "0a57745f-5ed6-4cd0-bd37-8d9871a9e009",
        "ee38e406-3e8a-4e78-b132-4293abbc93a2",
    }
)


def _suppressed_article(article: dict[str, Any]) -> bool:
    if str(article.get("id") or "").strip() in SUPPRESSED_ARTICLE_IDS:
        return True
    url = str(article.get("url") or article.get("link") or "").strip()
    return url.split("?", 1)[0].split("#", 1)[0].rstrip("/") in {
        value.rstrip("/") for value in SUPPRESSED_ARTICLE_URLS
    }

CN_TZ = timezone(timedelta(hours=8))
TONES = ("#c26b4f", "#6b8fc2", "#c2a04f", "#7a9d6b", "#9d6bc2", "#c26b8a", "#4f9d8f", "#8f6b4f")


def _source_logos() -> tuple[dict[str, str], dict[str, str]]:
    """The real source avatars kept in seeds/sources.full.json, by id and by name."""
    path = Path(__file__).resolve().parent.parent / "seeds" / "sources.full.json"
    try:
        seeds = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}, {}
    by_id: dict[str, str] = {}
    by_name: dict[str, str] = {}
    for seed in seeds if isinstance(seeds, list) else []:
        logo = str((seed.get("config") or {}).get("logo") or "").strip()
        if not logo:
            continue
        if seed.get("source_id"):
            by_id[str(seed["source_id"])] = logo
        if seed.get("name"):
            by_name[str(seed["name"])] = logo
    return by_id, by_name


# collection sources outside the OSS seed list, with their real avatars checked in
# under web/public/logos/sources
EXTRA_LOGOS = {
    "nairametrics-com-feed": "logos/sources/nairametrics.png",
    "podcast-nvidia-ai": "logos/sources/nvidia-blog.png",
    "stackoverflow-ai": "logos/sources/stackoverflow.png",
    "unite-ai": "logos/sources/unite.ai.png",
    "wechat-machineheart": "logos/sources/wechat-machineheart.jpg",
    "kz-kursiv-media-feed": "logos/sources/kursiv.media.png",
}
SOURCE_LOGOS, SOURCE_LOGOS_BY_NAME = _source_logos()

COUNTRY_EXACT_NAMES = {
    "trend news agency (azerbaijan)": "en-trend-az-azerbaijan",
    "главные новости казахстана - tengrinews.kz": "tengrinews-kz-news-rss",
    "economic news": "news-az-rss-xml",
    "азия-плюс": "asiaplus-news-feed",
    "maghreb émergent": "maghrebemergent-news-fr-feed",
    "gazeta.uz": "gazeta-uz-en-rss",
    "kursiv media казахстан": "kz-kursiv-media-feed",
    "informburo.kz: cвежие новости казахстана и мира": "informburo-kz-rss-pubsubhubbub-feed-xml",
}

SOURCE_NAME_ALIASES = {
    "nairametrics": "nairametrics-com-feed",
    "digital news asia": "digitalnewsasia-com-rss-xml",
    "digitalnewsasia": "digitalnewsasia-com-rss-xml",
    "asean": "asean-org-feed",
    "wamda": "wamda-com-feed",
    "techsauce": "techsauce-co-feed",
}
SOURCE_HOST_ALIASES = {
    "nairametrics.com": "nairametrics-com-feed",
    "digitalnewsasia.com": "digitalnewsasia-com-rss-xml",
    "asean.org": "asean-org-feed",
    "wamda.com": "wamda-com-feed",
    "en.trend.az": "en-trend-az-azerbaijan",
    "trend.az": "en-trend-az-azerbaijan",
    "tengrinews.kz": "tengrinews-kz-news-rss",
    "news.az": "news-az-rss-xml",
    "asiaplus.news": "asiaplus-news-feed",
    "maghrebemergent.news": "maghrebemergent-news-fr-feed",
    "gazeta.uz": "gazeta-uz-en-rss",
    "kz.kursiv.media": "kz-kursiv-media-feed",
    "informburo.kz": "informburo-kz-rss-pubsubhubbub-feed-xml",
    "techsauce.co": "techsauce-co-feed",
}
SOURCE_DISPLAY_NAMES = {
    "nairametrics-com-feed": "Nairametrics",
    "digitalnewsasia-com-rss-xml": "Digital News Asia",
    "asean-org-feed": "ASEAN",
    "wamda-com-feed": "Wamda",
    "en-trend-az-azerbaijan": "Trend News Agency (Azerbaijan)",
    "tengrinews-kz-news-rss": "Главные новости Казахстана - Tengrinews.kz",
    "news-az-rss-xml": "Economic news",
    "asiaplus-news-feed": "Азия-Плюс",
    "maghrebemergent-news-fr-feed": "Maghreb Émergent",
    "gazeta-uz-en-rss": "Gazeta.uz",
    "kz-kursiv-media-feed": "Kursiv Media Казахстан",
    "informburo-kz-rss-pubsubhubbub-feed-xml": "Informburo.kz: Cвежие новости Казахстана и мира",
    "techsauce-co-feed": "TechSauce",
}
SOURCE_TITLE_ALIASES = (
    (("尼日利亚央行", "网络安全风险", "金融业技能需求"), "nairametrics-com-feed"),
    (("cbn says ai", "cyber security risks", "new skills in financial sector"), "nairametrics-com-feed"),
)


def _source_id_for_item(item: dict[str, Any]) -> str:
    """Resolve source identity when a legacy row lost source_id or source name."""
    sid = str(item.get("sid") or item.get("source_id") or item.get("sourceId") or "").strip()
    if sid and sid.lower() not in {"采集", "采集源", "unknown", "未分类", "none", "null"}:
        if sid in SOURCE_DISPLAY_NAMES or sid == "hackernews-firebase" or sid.startswith("discovery-one-xhs-"):
            return sid
    else:
        sid = ""
    name = str(item.get("source") or item.get("sourceName") or "").strip().lower()
    if name in COUNTRY_EXACT_NAMES:
        return COUNTRY_EXACT_NAMES[name]
    normalized = re.sub(r"[^a-z0-9]+", " ", name).strip()
    for alias, source_id in SOURCE_NAME_ALIASES.items():
        if normalized == alias or alias in normalized:
            return source_id
    url = str(item.get("url") or item.get("link") or "").strip()
    try:
        host = (urlsplit(url).hostname or "").lower().removeprefix("www.")
    except ValueError:
        host = ""
    if host in SOURCE_HOST_ALIASES:
        return SOURCE_HOST_ALIASES[host]
    title = re.sub(r"\s+", " ", " ".join(
        str(item.get(key) or "") for key in ("title", "cn", "title_zh", "titleCn")
    ).lower()).strip()
    for terms, source_id in SOURCE_TITLE_ALIASES:
        if all(term in title for term in terms):
            return source_id
    return sid


def _source_logo(row: dict[str, Any]) -> str | None:
    sid = _source_id_for_item(row)
    name = str(row.get("source") or "").strip()
    return SOURCE_LOGOS.get(sid) or SOURCE_LOGOS_BY_NAME.get(name) or EXTRA_LOGOS.get(sid) or None


def _seed_source_names() -> dict[str, str]:
    """source_id → display name, from the shipped source seed."""
    path = Path(__file__).resolve().parent.parent / "seeds" / "sources.full.json"
    try:
        seeds = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {
        str(seed["source_id"]): str(seed["name"])
        for seed in seeds if isinstance(seed, dict) and seed.get("source_id") and seed.get("name")
    }


@lru_cache(maxsize=1)
def _seed_source_ids() -> dict[str, str]:
    """display name → source_id, for collection rows that carry only the name."""
    return {name: source_id for source_id, name in _seed_source_names().items()}


@lru_cache(maxsize=1)
def _seed_dedicated_rules() -> tuple[dict[str, list[str]], dict[str, dict[str, Any]]]:
    """Dedicated mounts and their channel rules, from ``seeds/channels.full.json``.

    The dev workbench's own SQLite channels can stay on the demo profile while
    the public feeds follow the full business-line channels; the shipped seed
    is the rule set the platform surfaces must obey in either case.
    """
    path = Path(__file__).resolve().parent.parent / "seeds" / "channels.full.json"
    try:
        seeds = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}, {}
    names = _seed_source_names()
    keys: dict[str, list[str]] = {}
    channels: dict[str, dict[str, Any]] = {}
    for raw in seeds if isinstance(seeds, list) else []:
        if not isinstance(raw, dict):
            continue
        channel_id = str(raw.get("channel_id") or "")
        mounts = [
            str(mount["source_id"])
            for mount in raw.get("dedicated_sources") or []
            if isinstance(mount, dict) and mount.get("source_id")
        ]
        if not channel_id:
            continue
        rules = []
        for rule in raw.get("rules") or []:
            if not isinstance(rule, dict) or rule.get("enabled") is False:
                continue
            rules.append(
                {
                    "rule_id": str(rule.get("rule_id") or ""),
                    "name": str(rule.get("name") or ""),
                    "mode": str(rule.get("mode") or "include").lower(),
                    "priority": int(rule.get("priority") or 100),
                    "conditions": rule.get("conditions"),
                    "require_include": list(rule.get("requireInclude") or []),
                    "source_ids": list(rule.get("sourceIds") or []),
                }
            )
        channels[channel_id] = {
            "channel_id": channel_id,
            "regions": [str(region) for region in raw.get("regions") or []],
            "dedicated_sources": set(mounts),
            "rules": rules,
        }
        for source_id in mounts:
            for key in (source_id, names.get(source_id)):
                if not key:
                    continue
                bucket = keys.setdefault(key, [])
                if channel_id not in bucket:
                    bucket.append(channel_id)
    return keys, channels


def _dedicated_rules(
    base: dict[str, Any] | None = None,
) -> tuple[dict[str, list[str]], dict[str, dict[str, Any]]]:
    """The seed's dedicated mounts plus any a baked snapshot already carries."""
    seed_keys, seed_channels = _seed_dedicated_rules()
    keys = {key: list(channels) for key, channels in seed_keys.items()}
    channels = dict(seed_channels)
    if isinstance(base, dict):
        for article in base.get("articles") or []:
            if not isinstance(article, dict):
                continue
            mounted = [str(c) for c in article.get("dedicated") or [] if c]
            name = str(article.get("source") or "").strip()
            if not mounted or not name:
                continue
            for channel_id in mounted:
                bucket = keys.setdefault(name, [])
                if channel_id not in bucket:
                    bucket.append(channel_id)
                channels.setdefault(
                    channel_id,
                    {"channel_id": channel_id, "regions": [], "dedicated_sources": set(), "rules": []},
                )
    return keys, channels


def _in_sources(item: dict[str, Any], sources: set[str]) -> bool:
    """Whether a record belongs to one of the given source ids or names."""
    sid = _source_id_for_item(item)
    name = str(item.get("source") or "")
    return bool((sid and sid in sources) or (name and name in sources))


def _dedicated_channels(
    item: dict[str, Any],
    keys: dict[str, list[str]],
    channels: dict[str, dict[str, Any]],
) -> list[str] | None:
    """The channels a live record is dedicated to; ``None`` when it is shared.

    An empty list means the source is dedicated but every mounted channel's
    gate or exclusion rules rejected the record: it stays in the collection,
    off both the platform feed and the channel page.
    """
    mounted: list[str] = []
    sid = str(item.get("sid") or "")
    name = str(item.get("source") or "")
    source_id = _source_id_for_item(item) or sid or _seed_source_ids().get(name, name)
    if source_id in SOURCE_DISPLAY_NAMES and "country" in keys.get(source_id, []):
        return ["country"]
    keys_to_try = (sid, name, source_id, SOURCE_DISPLAY_NAMES.get(source_id, ""))
    for key in keys_to_try:
        for channel_id in keys.get(key, []) if key else []:
            if channel_id not in mounted:
                mounted.append(channel_id)
    if not mounted:
        return None
    from .channels.engine import match_signal

    signal = {
        "source_id": source_id,
        "title": f"{item.get('title') or ''} {item.get('cn') or ''}".strip(),
        "summary": str(item.get("summary") or item.get("why") or ""),
        "topics": item.get("topics") or [],
        "content_type": str(item.get("cat") or "article"),
        "source_tier": "",
    }
    matched: list[str] = []
    for channel_id in mounted:
        channel = channels.get(channel_id)
        if channel is None or not channel.get("rules"):
            matched.append(channel_id)
            continue
        if match_signal(channel, signal, dedicated_channels={channel_id}):
            matched.append(channel_id)
    return matched

# a story's picture, under whichever name the collectors store it; a missing key is NULL
COVER_PATHS = tuple(
    path
    for name in ("图片链接", "封面", "封面图", "图片", "头图", "cover", "image", "媒体资源")
    for path in (f'$."{name}"', f'$."{name}"."link"', f'$."{name}"."url"')
) + ('$."媒体资源"."images"[0]."url"',)


def connect():
    """The dev collection database, or None where it is not configured."""
    host = os.environ.get("MYSQL_HOST")
    if not host:
        return None
    try:
        import pymysql

        return pymysql.connect(
            host=host,
            port=int(os.environ.get("MYSQL_PORT") or 3306),
            user=os.environ.get("MYSQL_USER") or "",
            password=os.environ.get("MYSQL_PASSWORD") or "",
            database=os.environ.get("MYSQL_DATABASE") or "",
            cursorclass=pymysql.cursors.SSDictCursor,
            connect_timeout=3,
            read_timeout=30,
        )
    except Exception as exc:  # noqa: BLE001 - a page must never break on this
        log.warning("live feed database unavailable: %s", type(exc).__name__)
        return None


def _expr(path: str) -> str:
    return f"JSON_UNQUOTE(JSON_EXTRACT(CAST(fields AS JSON), '{path}'))"


def _key(name: str) -> str:
    return _expr(f'$."{name}"')


def _raw(path: str) -> str:
    return f"JSON_EXTRACT(CAST(fields AS JSON), '{path}')"


def _json(value: Any, default: Any) -> Any:
    if value is None:
        return default
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default


def _num(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def now_iso() -> str:
    return datetime.now(CN_TZ).isoformat(timespec="seconds")


def _cover(value: Any) -> str:
    candidates = _json(value, [])
    for candidate in candidates if isinstance(candidates, list) else []:
        found = image_url(candidate)
        if found:
            return found
    return ""


def _tone(source: str) -> str:
    return TONES[sum(map(ord, source)) % len(TONES)] if source else TONES[0]


def _score(row: dict[str, Any]) -> float:
    """One score across papers (质量分) and news (影响分/新颖度/可行动性)."""
    quality = _num(row.get("q"))
    impact = _num(row.get("impact"))
    if impact:
        return 0.6 * impact + 0.2 * _num(row.get("novel")) + 0.2 * _num(row.get("action"))
    return quality


def _cat(row: dict[str, Any]) -> str:
    sid = str(row.get("sid") or "")
    source = str(row.get("source") or "")
    stype = str(row.get("stype") or "")
    route = str(row.get("route") or "")
    if sid.startswith("discovery-one-xhs-") or route == "Xhs" or "小红书" in source:
        return "xhs"
    if sid == "hackernews-firebase" or route == "HackerNews" or source == "Hacker News":
        return "hn"
    if stype == "论文":
        return "paper"
    if stype == "视频":
        return "video"
    if stype == "播客":
        return "podcast"
    if stype == "公众号":
        return "wechat"
    if route in ("X", "Social") or source.startswith("X ·"):
        return "x"
    return "article"


VIEW_TYPES = {
    "article": "essay",
    "hn": "hn",
    "wechat": "essay",
    "paper": "paper",
    "video": "video",
    "podcast": "podcast",
    "x": "thread",
    "xhs": "note",
}
CONTENT_TYPES = {"paper": "paper", "video": "video", "podcast": "podcast"}

TOPICS_EXPR = _raw('$."主题"')
LINK_EXPR = _expr('$."链接"."link"')
MEDIA_EXPR = _raw('$."媒体资源"')
PUBLIC_SCOPE = "scope_type='public' AND owner_user_id=''"

COLS = ", ".join(
    [
        "record_id",
        f"{_key('质量分')} AS q",
        f"{_key('影响分')} AS impact",
        f"{_key('新颖度')} AS novel",
        f"{_key('可行动性')} AS action",
        f"{_key('中文标题')} AS cn",
        f"{_key('标题')} AS title",
        f"{_key('为何重要')} AS why",
        f"{_key('中文摘要')} AS summary",
        f"{_key('卡片短摘要')} AS card",
        f"{_key('阅读看点')} AS points",
        f"{_key('来源')} AS source",
        f"{_key('分类')} AS category",
        f"{TOPICS_EXPR} AS topics",
        f"{LINK_EXPR} AS url",
        # Only a URL can be a card cover. Never return the full media document
        # (which may include all the parsed article blocks) for every card.
        "JSON_ARRAY(" + ", ".join(
            f"IF(JSON_TYPE({_raw(p)})='STRING', LEFT({_expr(p)},1500), NULL)"
            for p in COVER_PATHS
        ) + ") AS covers",
        f"{_key('来源类型')} AS stype",
        f"{_key('路由来源')} AS route",
        f"{_key('source_id')} AS sid",
        f"{_key('分类体系')} AS tax",
        f"{_key('发布时间')} AS published",
        "updated_at",
    ]
)


def _row(row: dict[str, Any]) -> dict[str, Any] | None:
    title = str(row.get("title") or "").strip()
    cn = str(row.get("cn") or "").strip()
    if not title and not cn:
        return None
    tax = _json(row.get("tax"), {})
    relevance = str((tax or {}).get("relevance") or "") if isinstance(tax, dict) else ""
    if relevance == "off_topic":
        return None
    tax_topics = [str(t).strip() for t in (tax.get("topics") or []) if str(t).strip()] if isinstance(tax, dict) else []
    why = str(row.get("why") or "").strip() or str(row.get("summary") or "").strip()
    for prefix in ("背景：", "背景价值："):
        if why.startswith(prefix):
            why = why[len(prefix):]
    summary = str(row.get("summary") or "").strip()
    if not summary:
        summary = str(row.get("card") or "").strip() or str(row.get("points") or "").strip()
    topics = _json(row.get("topics"), [])
    published = _num(row.get("published"))
    updated = row.get("updated_at")
    if isinstance(updated, datetime) and updated.tzinfo is None:
        updated = updated.replace(tzinfo=CN_TZ)
    updated_ms = int(updated.timestamp() * 1000) if isinstance(updated, datetime) else 0
    cat = _cat(row)
    cover = _cover(row.get("covers"))
    return {
        "id": str(row.get("record_id") or ""),
        "title": title or cn,
        "cn": cn,
        "why": why,
        "summary": summary,
        "read": str(row.get("points") or "").strip(),
        "source": str(row.get("source") or "").strip(),
        "sid": str(row.get("sid") or "").strip(),
        "category": str(row.get("category") or "").strip(),
        "topics": [str(t).strip() for t in topics if isinstance(topics, list) and str(t).strip()],
        "tax_topics": tax_topics,
        "url": str(row.get("url") or "").strip(),
        "cover": note_asset(cover) if cat == "xhs" else cover,
        "logo": _source_logo(row),
        "score": round(_score(row), 1),
        "cat": cat,
        "published_ms": int(published) if published else updated_ms,
    }


def _card_rows(cur):
    # SSDictCursor.fetchall() explicitly buffers the entire result.
    return cur.fetchall_unbuffered() if hasattr(cur, "fetchall_unbuffered") else cur.fetchall()


def _fetch(cur, start: datetime, end: datetime) -> list[dict[str, Any]]:
    cur.execute(
        f"SELECT {COLS} FROM records WHERE table_key='条目表' AND {PUBLIC_SCOPE} "
        "AND updated_at >= %s AND updated_at < %s ORDER BY updated_at DESC LIMIT 5000",
        (start, end),
    )
    items = []
    for row in _card_rows(cur):
        item = _row(row)
        if item:
            items.append(item)
    return items


def _fetch_ids(cur, ids: list[str]) -> list[dict[str, Any]]:
    """Records the brief references that were updated on another day."""
    marks = ", ".join(["%s"] * len(ids))
    cur.execute(
        f"SELECT {COLS} FROM records WHERE table_key='条目表' AND {PUBLIC_SCOPE} AND record_id IN ({marks}) LIMIT 200",
        tuple(ids),
    )
    items = []
    for row in _card_rows(cur):
        item = _row(row)
        if item:
            items.append(item)
    return items


# The collection's tags describe what a story is about, not whether it is an
# AI story: 分类 is a media type (中文媒体), 主题 carries generic labels
# (监管/产品/融资), and the taxonomy's bare ``AI`` label maps from
# ``enterprise-adoption``. The gate therefore leans on three independent
# signals — the taxonomy's AI topics, the title's own words and the paper
# venue — and asks the model about the stories in between instead of
# trusting any single tag.
CORE_EN = {
    "foundation-models", "agents", "agentic", "multimodal", "safety-alignment",
    "evaluation", "training-inference", "reasoning", "retrieval-memory",
    "coding", "on-device",
}
CORE_ZH = {
    "LLM", "Agent", "多模态", "推理", "RAG", "端侧", "具身智能", "大模型",
    "AIGC", "智能体", "算力芯片云", "前沿模型公司",
}
# outlets whose every story is AI news; baked cards from them carry no tags
AI_OUTLETS = (
    "OpenAI", "DeepMind", "NVIDIA", "Mistral", "Last Week in AI", "METR",
    "Epoch AI", "TechCrunch AI", "Stanford", "Microsoft Research",
    "Nature Machine", "arXiv", "量子位", "硅谷 101", "AI 炼金术",
    "Cognitive Revolution", "No Priors", "Two Minute Papers", "Pandaily",
)
# 'agent' alone matches "Agent Orange"; \bAI\b misses "AI生产率" (CJK counts
# as word characters), so the AI token needs letter lookarounds instead.
TITLE_TERMS = tuple(term for term in _STRONG_TERMS if term != "agent")
AI_TOKEN = re.compile(r"(?<![A-Za-z])AI(?![A-Za-z])")


def _title_evidence(item: dict[str, Any]) -> bool:
    title = f"{item.get('title') or ''} {item.get('cn') or ''}"
    if AI_TOKEN.search(title):
        return True
    lowered = title.lower()
    return any(term in lowered for term in TITLE_TERMS)


def _gate_bands(item: dict[str, Any]) -> tuple[bool, bool]:
    """(auto_keep, evidence): how sure the gate is that a story is AI news.

    ``auto_keep`` stories need no model call; stories with ``evidence`` but no
    proof form the band the model judges; a story with neither never reaches
    the platform.
    """
    if item.get("cat") == "paper":
        return True, True
    topics = item.get("topics") or []
    tax_core = bool(set(item.get("tax_topics") or []) & CORE_EN)
    zh_core = bool(set(topics) & CORE_ZH)
    if str(item.get("source") or "").startswith("GitHub") and (zh_core or "AI" in topics):
        return True, True
    auto_keep = _title_evidence(item) or (zh_core and tax_core)
    evidence = (
        auto_keep
        or zh_core
        or tax_core
        or bool(item.get("tax_topics"))
        or any(tag != "其他" for tag in topics)
        or item.get("category") != "其他"
        or any(
            term in f"{item.get('summary') or ''} {item.get('why') or ''}".lower()
            for term in TITLE_TERMS
        )
    )
    return auto_keep, evidence


_gate_cache: dict[str, tuple[float, bool]] = {}
GATE_TTL = 6 * 3600


def _gate_verdicts(band: list[dict[str, Any]], settings: Settings | None) -> dict[str, bool]:
    """Model verdicts for the gate's ambiguous band, cached per record."""
    out: dict[str, bool] = {}
    now = time.time()
    pending: list[dict[str, Any]] = []
    for item in band:
        hit = _gate_cache.get(item["id"])
        if hit and now - hit[0] < GATE_TTL:
            out[item["id"]] = hit[1]
        else:
            pending.append(
                {
                    "signal_id": item["id"],
                    "title": item["cn"] or item["title"],
                    "summary": item["summary"] or item["why"] or "",
                }
            )
    if pending and settings is not None:
        from .relevance import _llm_batch
        from .util import map_concurrent

        chunks = [pending[start : start + 12] for start in range(0, len(pending), 12)]
        for chunk, verdicts in zip(
            chunks,
            map_concurrent(
                lambda c: _llm_batch(c, settings), chunks, settings.llm_concurrency
            ),
            strict=True,
        ):
            for entry in chunk:
                score = (verdicts or {}).get(entry["signal_id"])
                out[entry["signal_id"]] = bool(score is not None and score >= 0.5)
    for entry in pending:
        verdict = out.get(entry["signal_id"], False)  # no model: fail closed
        _gate_cache[entry["signal_id"]] = (now, verdict)
        out[entry["signal_id"]] = verdict
    return out


def gate_records(
    items: list[dict[str, Any]], settings: Settings | None
) -> list[dict[str, Any]]:
    """The records that pass the AI relevance gate, keeping their order."""
    keep: set[str] = set()
    band: list[dict[str, Any]] = []
    for item in items:
        auto_keep, evidence = _gate_bands(item)
        if auto_keep:
            keep.add(item["id"])
        elif evidence:
            band.append(item)
    for record_id, ok in _gate_verdicts(band, settings).items():
        if ok:
            keep.add(record_id)
    return [item for item in items if item["id"] in keep]


def _baked_card_ok(article: dict[str, Any]) -> bool:
    """A baked card's own AI evidence; legacy imports were forced past the gate."""
    if article.get("dedicated"):
        return True
    source = str(article.get("source") or "")
    if any(name in source for name in AI_OUTLETS):
        return True
    title = (
        f"{article.get('title') or ''} {article.get('title_zh') or ''} "
        f"{article.get('summary') or ''}"
    )
    if AI_TOKEN.search(title):
        return True
    lowered = title.lower()
    return any(term in lowered for term in TITLE_TERMS)


def _baked_dedicated_article(
    article: dict[str, Any],
    keys: dict[str, list[str]],
    channels: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    """Apply the current dedicated-source map to a historical card.

    Older snapshots predate a source being mounted to a channel, so those cards
    have no ``dedicated`` field. Resolve the source name against the seed map,
    attach its channel membership, and drop cards rejected by a channel gate.
    This keeps a static snapshot consistent with the live merge after a mount
    is added.
    """
    if not isinstance(article, dict):
        return None
    if article.get("dedicated") and _source_id_for_item(article) not in SOURCE_DISPLAY_NAMES:
        return article
    mounted = _dedicated_channels(article, keys, channels)
    if mounted is None:
        return article
    if not mounted:
        return None
    return {**article, "dedicated": mounted}


def _terms(rows: list[dict[str, Any]]) -> Counter:
    counter: Counter = Counter()
    for row in rows:
        label = row.get("category") or ""
        # 中文媒体 is the outlet's media type, not a story topic
        if label and label not in ("其他", "中文媒体"):
            counter[label] += 1
        for tag in row.get("topics") or []:
            if tag and tag != "其他":
                counter[tag] += 1
    return counter


def _brief(cur, day: str) -> dict[str, Any] | None:
    cur.execute(
        f"SELECT fields FROM records WHERE table_key='每日简报' AND {PUBLIC_SCOPE} "
        "AND JSON_UNQUOTE(JSON_EXTRACT(CAST(fields AS JSON), '$.\"简报ID\"'))=%s LIMIT 1",
        (day,),
    )
    row = next(iter(cur.fetchall()), None)
    if not row:
        return None
    fields = _json(row.get("fields"), {})
    return fields if isinstance(fields, dict) else None


def _public(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": item["id"],
        "title": item["title"],
        "cn": item["cn"],
        "why": item["why"][:160],
        "score": round(item["score"]),
        "source": item["source"],
        "url": item["url"],
        "cover": item["cover"],
        "logo": item.get("logo"),
    }


def _from_brief(brief: dict[str, Any], items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The day's curated bullets first, then the brief's remaining candidates by score."""
    payload = _json(brief.get("简报内容"), {})
    bullets = _json(brief.get("关键要点"), [])
    if not bullets and isinstance(payload, dict):
        bullets = payload.get("bullets") or []
    ids = _json(brief.get("信号记录ID"), [])
    if not isinstance(ids, list):
        ids = []
    by_id = {item["id"]: item for item in items}
    top: list[dict[str, Any]] = []
    used: set[str] = set()
    for index, bullet in enumerate(bullets if isinstance(bullets, list) else []):
        if not isinstance(bullet, dict):
            continue
        refs = bullet.get("refs") or []
        records = [by_id.get(ids[ref - 1]) for ref in refs if isinstance(ref, int) and 0 < ref <= len(ids)]
        record = next((r for r in records if r), None)
        title = str(bullet.get("title") or "").strip()
        text = str(bullet.get("text") or "").strip()
        if record:
            item = dict(record)
            item["title"] = record["title"]
            item["cn"] = title or record["cn"]
            item["why"] = text or record["why"]
        else:
            item = {
                "id": f"brief-{index}",
                "title": title,
                "cn": title,
                "why": text,
                "summary": text,
                "read": "",
                "source": "",
                "category": "",
                "topics": [],
                "url": "",
                "cover": "",
                "score": float(92 - index * 3),
                "cat": "article",
                "published_ms": 0,
            }
        if item["id"] in used:
            continue
        used.add(item["id"])
        top.append(item)
    # the brief's reference list is the day's candidate pool; fill the score board from it
    rest = [by_id[i] for i in ids if i in by_id and i not in used]
    rest.sort(key=lambda it: it["score"], reverse=True)
    for item in rest:
        if len(top) >= 12:
            break
        used.add(item["id"])
        top.append(item)
    return top


def daily_board(
    day: str | None = None,
    *,
    conn=None,
    dedicated: set[str] | None = None,
    settings: Settings | None = None,
) -> dict[str, Any] | None:
    """A day's 日报 board from collected records; None when no database is configured.

    Channel-only sources never reach the public board, so their records are
    dropped before the hot list, keyword cloud and score list are built. The
    board follows the platform's AI relevance gate, so its stories, terms and
    counts describe what the platform actually shows.
    """
    own = conn is None
    conn = conn or connect()
    if conn is None:
        return None
    excluded = set(dedicated) if dedicated is not None else set(_dedicated_rules()[0])
    try:
        with conn.cursor() as cur:
            if day:
                chosen = date.fromisoformat(day)
            else:
                cur.execute(f"SELECT MAX(updated_at) AS m FROM records WHERE table_key='条目表' AND {PUBLIC_SCOPE}")
                latest = next(iter(cur.fetchall()), {}).get("m")
                if latest is None:
                    return None
                chosen = latest.date() if isinstance(latest, datetime) else date.fromisoformat(str(latest)[:10])
            start = datetime.combine(chosen, datetime.min.time())
            end = start + timedelta(days=1)
            rows = [item for item in _fetch(cur, start, end) if not _in_sources(item, excluded)]
            if not rows:
                return {"live": True, "date": chosen.isoformat(), "count": 0, "hot": [], "keywords": [], "top": []}
            prev_rows = [item for item in _fetch(cur, start - timedelta(days=1), start) if not _in_sources(item, excluded)]
            brief = _brief(cur, chosen.isoformat())
            brief_rows = rows
            if brief:
                # the brief may cite records analysed on an earlier day
                ids = _json(brief.get("信号记录ID"), [])
                known = {item["id"] for item in rows}
                missing = [str(i) for i in ids if i not in known] if isinstance(ids, list) else []
                if missing:
                    brief_rows = rows + [
                        item for item in _fetch_ids(cur, missing[:200]) if not _in_sources(item, excluded)
                    ]
    except Exception as exc:  # noqa: BLE001 - the baked board stands
        log.warning("daily board query failed: %s", type(exc).__name__)
        return None
    finally:
        if own:
            conn.close()

    gated = gate_records(rows, settings)
    if brief:
        top_all = [item for item in _from_brief(brief, brief_rows) if not _in_sources(item, excluded)]
        # the brief's own bullets are curated; the records behind them are not
        keep_ids = {
            item["id"]
            for item in gate_records(
                [it for it in top_all if not str(it["id"]).startswith("brief-")], settings
            )
        }
        top = [it for it in top_all if str(it["id"]).startswith("brief-") or it["id"] in keep_ids]
    else:
        top = [
            item
            for item in gated
            if item["score"] > 0 and (item["cn"] or item["why"])
        ]
        top.sort(key=lambda it: it["score"], reverse=True)
    items = [_public(item) for item in top]
    hot = [{"id": it["id"], "title": it["title"], "cn": it["cn"], "heat": it["score"]} for it in items[:5]]

    counts = _terms(gated)
    before = _terms(gate_records(prev_rows, settings))
    peak = max(counts.values()) if counts else 1
    keywords = [
        {"term": term, "heat": round(100 * n / peak), "delta": n - before.get(term, 0)}
        for term, n in counts.most_common(18)
    ]
    result: dict[str, Any] = {
        "live": True,
        "date": chosen.isoformat(),
        "count": len(gated),
        "hot": hot,
        "keywords": keywords,
        "top": items,
    }
    if brief:
        result["source"] = "brief"
        result["title"] = str(brief.get("简报标题") or "")
        result["intro"] = str(brief.get("导语") or "")
    else:
        result["source"] = "records"
    return result


VIEW_COLS = COLS + ", " + ", ".join(
    [
        f"{_key('AI深度解读')} AS analysis",
        f"{_key('中文正文')} AS cnbody",
        f"{_key('原文')} AS rawbody",
        f"{MEDIA_EXPR} AS media",
        f"{_key('播客阅读')} AS podcast_reader",
        f"{_key('播客指标')} AS podcast_metrics",
        f"{_key('社媒指标')} AS social_metrics",
    ]
)

GUIDE = "由模型生成 · 仅供参考"
KIND_LABEL = {
    "paper": "论文",
    "video": "视频",
    "podcast": "播客",
    "wechat": "公众号",
    "hn": "Hacker News",
    "x": "X",
    "xhs": "小红书",
}


def _paras(text: Any, limit: int) -> list[str]:
    """Paragraphs from a plain-text body, capped and re-broken if it is one wall."""
    body = str(text or "").strip()
    if not body:
        return []
    if len(body) > limit:
        body = body[:limit]
        cut = max(body.rfind("\n"), body.rfind("。"))
        if cut > limit // 2:
            body = body[: cut + 1]
    out: list[str] = []
    for block in re.split(r"\r?\n\s*\r?\n", body):
        block = block.strip()
        if not block:
            continue
        if len(block) <= 700:
            out.append(block)
            continue
        buf = ""
        for piece in re.split(r"(?<=[。！？!?])\s+", block):
            if buf and len(buf) + len(piece) > 480:
                out.append(buf.strip())
                buf = piece
            else:
                buf += piece
        if buf.strip():
            out.append(buf.strip())
    return out


def _analysis(text: Any) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """The ``AI深度解读`` markdown as reader blocks: ``## 中文 || English`` headings, paragraphs between."""
    blocks: list[dict[str, Any]] = []
    toc: list[dict[str, str]] = []
    pending: list[str] = []

    def flush() -> None:
        for para in pending:
            blocks.append({"t": "p", "text": para})
        pending.clear()

    for raw in str(text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            flush()
            zh, _, en = line.lstrip("#").strip().partition("||")
            zh, en = zh.strip(), en.strip()
            num = f"{len(toc) + 1:02d}"
            sid = f"sec{num}"
            blocks.append({"t": "h", "id": sid, "num": num, "title": en or zh, "title_zh": zh})
            toc.append({"id": sid, "num": num, "label": zh or en})
        else:
            pending.append(line)
    flush()
    return blocks, toc


def _paper_body(row: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """The analysis first, then the record's own text (translated pairs when they line up)."""
    blocks, toc = _analysis(row.get("analysis"))
    zh = _paras(row.get("cnbody"), 6000)
    en = _paras(row.get("rawbody"), 9000)
    if not (zh or en):
        return blocks, toc
    num = f"{len(toc) + 1:02d}"
    sid = f"sec{num}"
    label = "中文全文" if zh else "原文"
    blocks.append({"t": "h", "id": sid, "num": num, "title": "Full text", "title_zh": label})
    toc.append({"id": sid, "num": num, "label": label})
    if zh:
        paired = len(zh) == len(en)
        for i, para in enumerate(zh):
            block: dict[str, Any] = {"t": "p", "text": en[i] if paired else para}
            if paired:
                block["text_zh"] = para
            blocks.append(block)
    else:
        for para in en:
            blocks.append({"t": "p", "text": para})
    return blocks, toc


def _ai_points(item: dict[str, Any]) -> dict[str, Any]:
    points: list[str] = []
    for value in (item.get("why"), item.get("read")):
        text = str(value or "").strip()
        if text and text not in points:
            points.append(text)
    return {"points": points[:4], "foot": GUIDE}


def _when(item: dict[str, Any]) -> str:
    ms = item.get("published_ms") or 0
    return datetime.fromtimestamp(ms / 1000, CN_TZ).strftime("%Y-%m-%d") if ms else ""


def _media(row: dict[str, Any]) -> dict[str, Any]:
    """The record's 媒体资源 object; the column is JSON_EXTRACTed, which can
    leave the original JSON string quoted one extra time."""
    value: Any = row.get("media")
    for _ in range(3):
        if isinstance(value, dict):
            return value
        if not isinstance(value, str):
            return {}
        try:
            value = json.loads(value)
        except (TypeError, ValueError):
            return {}
    return value if isinstance(value, dict) else {}


def _images(row: dict[str, Any]) -> list[str]:
    media = _media(row)
    images = media.get("images")
    return [
        str(img.get("url"))
        for img in images or []
        if isinstance(img, dict) and str(img.get("url") or "").startswith("http")
    ]


def _audio(row: dict[str, Any]) -> tuple[str, int]:
    """The episode's enclosure and duration, from the record's 媒体资源."""
    media = _media(row)
    audio = media.get("audio")
    if not isinstance(audio, dict):
        return "", 0
    url = str(audio.get("url") or "").strip()
    url = unwrap(url)
    if not url.startswith(("http://", "https://")):
        return "", 0
    try:
        seconds = int(float(audio.get("durationSec") or 0))
    except (TypeError, ValueError):
        seconds = 0
    return url, max(0, seconds)


def _view(
    item: dict[str, Any], row: dict[str, Any], *, settings: Settings | None = None,
    saved: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """A reader payload for a collected record, in the shape the workbench's Reader expects."""
    cat = item["cat"]
    title = item["title"] or item["cn"]
    title_zh = item["cn"] if item["cn"] and item["cn"] != title else None
    when = _when(item)
    deck = item["summary"] or item["why"]
    ai = _ai_points(item)
    tone = _tone(item["source"])
    source = item["source"] or "采集"

    if cat == "paper":
        blocks, toc = _paper_body(row)
        opening = _paras(row.get("rawbody"), 1600)
        return {
            "kind": "paper",
            "venue": f"{source} · {when}" if when else source,
            "title": title,
            "titleZh": title_zh,
            "authors": "",
            "abstract": opening[0] if opening else deck,
            "abstractZh": item["summary"] or None,
            "ai": ai,
            "body": blocks,
            "toc": toc,
            "refs": [],
        }
    if cat == "video":
        return {
            "kind": "video",
            "channel": source,
            "title": title,
            "titleZh": title_zh,
            "meta": f"{when} · 视频" if when else "视频",
            "poster": f"radial-gradient(120% 90% at 20% 10%, {tone} 0%, #4a3a44 42%, #17141a 80%)",
            "duration": 0,
            "desc": deck,
            "ai": ai,
            "analysis": [],
            "toc": [],
        }
    if cat == "podcast":
        audio, seconds = _audio(row)
        metrics = _json(row.get("podcast_metrics"), {})
        origin = str(metrics.get("transcript_source") or "") if isinstance(metrics, dict) else ""
        if deck and deck not in ai["points"]:
            ai["points"].insert(0, deck)
        return {
            "kind": "podcast",
            "show": source,
            "title": title,
            "titleZh": title_zh,
            "meta": when,
            "duration": seconds,
            "audio": audio,
            "showId": item.get("sid") or source,
            "cover": item.get("cover") or next(iter(_images(row)), ""),
            "ai": ai,
            "deepAnalysis": str(row.get("analysis") or ""),
            **podcast_reading(_json(row.get("podcast_reader"), {}), duration=seconds,
                              source=origin, raw=str(row.get("rawbody") or "")),
            "toc": [],
        }
    if cat == "x":
        text = str(row.get("rawbody") or "").strip() or deck
        return {
            "kind": "thread",
            **thread_content(source, text, _json(row.get("social_metrics"), {}), _media(row)),
            "ago": when,
            "tone": tone,
            "title": title,
            "titleZh": title_zh,
            "ai": ai,
            "toc": [],
        }
    if cat in ("hn", "xhs"):
        raw = str(row.get("rawbody") or "")
        media = _media(row)
        if cat == "hn":
            return {"kind": "hn", "when": when, "ai": ai, "toc": [], **hacker_news(item, raw, media)}
        return {"kind": "note", "ago": when, "ai": ai, "toc": [],
                **xiaohongshu(item, raw, _json(row.get("social_metrics"), {}), media)}
    # article / wechat share the essay layout
    blocks, _ = _analysis(row.get("analysis"))
    toc = []
    if blocks:
        # AI headings often mirror the original. Keep them under one index entry.
        for block in blocks:
            if block["t"] == "h":
                block.update(level=3, num="")
        blocks.insert(0, {"t": "h", "title": "AI 解读", "id": "analysis", "num": "01"})
        toc.append({"id": "analysis", "num": "01", "label": "AI 解读"})
    if saved and settings:
        body, note, via = snapshot_body(item, saved, settings)
    else:
        body, note, via = article_body(item, row, _media(row), settings)
    blocks.extend(body)
    for block in body:
        if block["t"] == "h":
            block["num"] = f"{len(toc) + 1:02d}"
            label = block.get("title_zh") or block["title"]
            toc.append({"id": block["id"], "num": block["num"], "label": truncate(label, 48)})
    words = sum(len(b.get("text", "")) + sum(map(len, b.get("items", []))) for b in blocks)
    read_min = max(1, round(words / 900))
    return {
        "kind": "essay",
        "readerRev": EXTRACT_REV,
        "readerSource": via,
        "kicker": f"{KIND_LABEL.get(cat, '网页')} · {source}",
        "title": title,
        "titleZh": title_zh,
        "deck": deck,
        "initials": source[:1],
        "author": source,
        "meta": f"{when} · {read_min} min read" if when else f"{read_min} min read",
        "ai": ai,
        "blocks": blocks,
        "note": note,
        "toc": toc,
        "filed": [value for value in [item["category"], *item["topics"][:2]] if value],
    }


_snapshot_lock = Lock()


@lru_cache(maxsize=1)
def _snapshot_articles(path: Path, mtime_ns: int) -> dict[str, bytes]:
    """Only server-published, eligible cards are allowed to supply source URLs."""
    data = from_json(path.read_bytes())
    cards = data.get("articles") if isinstance(data, dict) else None
    if not isinstance(cards, list):
        return {}
    return {
        a["id"]: to_json(a) for a in cards
        if isinstance(a, dict) and isinstance(a.get("id"), str)
        and a.get("cat") in ("article", "wechat") and _baked_card_ok(a)
    }


def _snapshot_view(card: dict[str, Any], settings: Settings) -> dict[str, Any]:
    old = card.get("view")
    if not isinstance(old, dict) or old.get("kind") != "essay":
        old = {}
    item = {
        "id": card["id"], "cat": card["cat"],
        "title": card.get("title") or card.get("title_zh") or "",
        "cn": card.get("title_zh") or "", "summary": card.get("summary") or "",
        "source": card.get("source") or "", "url": card.get("url") or "",
        "cover": card.get("image") or "", "category": "", "topics": [], "why": "",
    }
    view = _view(item, {}, settings=settings, saved=old)
    view["logo"] = card.get("logo")
    view["ai"]["points"] = card.get("ai_points") or []
    stamp = str(card.get("published_at") or "")[:10]
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", stamp):
        view["meta"] = f"{stamp} · {view['meta']}"
    if view["readerSource"] == "source":
        # Some historical feed summaries repeat the first 3,000 characters.
        # Only shorten the lead if a full source has actually been restored.
        deck = re.sub(r"^Featured\s*→\s*", "", view["deck"])
        view["deck"] = truncate(deck, 220)
    for key in ("title", "titleZh", "deck", "ai", "author", "initials", "kicker", "filed", "logo"):
        if old.get(key):
            view[key] = old[key]
    return view


_view_cache: dict[tuple, tuple[float, bytes, bytes]] = {}
_view_lock = Lock()
VIEW_CACHE_BYTES = 4 * 1024 * 1024
VIEW_TTL = 600


def _remember_view(key: tuple, view: dict[str, Any], identity: bytes = b"") -> None:
    # A Pages sync opens every story in sequence. Bound the retained memory
    # by the actual encoded size, even for a few unusually long articles.
    payload = to_json(view)
    if len(payload) > VIEW_CACHE_BYTES:
        return
    with _view_lock:
        _view_cache.pop(key, None)
        used = sum(len(value) for _, value, _ in _view_cache.values())
        while _view_cache and (used + len(payload) > VIEW_CACHE_BYTES or len(_view_cache) >= 512):
            _, oldest, _ = _view_cache.pop(next(iter(_view_cache)))
            used -= len(oldest)
        _view_cache[key] = (time.time(), payload, identity)


def live_view(record_id: str, *, settings: Settings | None = None) -> dict[str, Any] | None:
    """The full reader payload for one collected record, cached for a few minutes."""
    path = settings.site_dir / "app/data/discovery-one.json" if settings else None
    try:
        mtime = path.stat().st_mtime_ns if path else None
    except OSError:
        mtime = None
    key = (record_id, path, mtime, settings.reader_fetch_enabled if settings else False)
    hit = _view_cache.get(key)
    if hit and time.time() - hit[0] < VIEW_TTL:
        return from_json(hit[1])
    conn = connect()
    if conn is None:
        return None
    try:
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT {VIEW_COLS} FROM records WHERE table_key='条目表' AND {PUBLIC_SCOPE} AND record_id=%s LIMIT 1",
                (record_id,),
            )
            row = cur.fetchone()
    except Exception as exc:  # noqa: BLE001 - the reader falls back to the card
        log.warning("live view query failed: %s", type(exc).__name__)
        return None
    finally:
        conn.close()
    item = _row(row) if row else None
    if item:
        view = _view(item, row, settings=settings)
        identity_fields = (item["cat"], item["url"], item["title"], item["published_ms"])
    elif not row and settings and path and mtime is not None:
        try:
            with _snapshot_lock:
                card = _snapshot_articles(path, mtime).get(record_id)
        except (OSError, ValueError):
            return None
        if not card:
            return None
        article = from_json(card)
        view = _snapshot_view(article, settings)
        identity_fields = tuple(article.get(field) for field in ("cat", "url", "title", "published_at"))
    else:
        return None
    # Revalidate visibility and identity before using an expired layout. The
    # record ID is in the cache key, but collectors can replace a record.
    identity = hashlib.sha256(to_json(identity_fields)).digest() if all(identity_fields) else b""
    if hit and identity and identity == hit[2] and view.get("readerSource") in ("text", "snapshot"):
        previous = from_json(hit[1])
        if lost_layout(previous, view):
            view = previous
    _remember_view(key, view, identity)
    return view


def _article_entry(item: dict[str, Any], now_ms: int, dedicated: list[str] | None = None) -> dict[str, Any]:
    """One snapshot-shaped article card for a collected record."""
    score = round(item["score"]) if item["score"] > 0 else None
    source_id = _source_id_for_item(item)
    raw_source = str(item["source"] or "").strip()
    if raw_source.lower() in {"采集", "采集源", "unknown", "未分类", "none", "null"}:
        raw_source = ""
    source_name = raw_source or SOURCE_DISPLAY_NAMES.get(source_id) or "采集"
    return {
        "id": item["id"],
        "cat": item["cat"],
        "source": source_name,
        "mark": source_name[:1],
        "tone": _tone(source_name),
        "age": round(max(0.0, (now_ms - item["published_ms"]) / 3600000), 1) if item["published_ms"] else 0.0,
        "title": item["title"],
        "title_zh": item["cn"],
        "summary": item["summary"],
        "unread": False,
        "url": item["url"],
        "logo": item.get("logo"),
        "published_at": datetime.fromtimestamp(item["published_ms"] / 1000, CN_TZ).strftime("%Y-%m-%d %H:%M")
        if item["published_ms"]
        else "",
        "content_type": CONTENT_TYPES.get(item["cat"], "article"),
        "view_type": VIEW_TYPES.get(item["cat"], "essay"),
        "image": item["cover"] or None,
        "score": score,
        "ai_points": [item["read"]] if item["read"] else [],
        "dedicated": list(dedicated or []) or None,
    }


CHANNEL_LIMIT = 200
ARCHIVE_DAYS = 30


def _channel_order(card: dict[str, Any]) -> tuple[str, str]:
    # Display ages round to six minutes and change on each refresh. The
    # publication minute and ID keep the last slot stable, even after a restart.
    stamp = card.get("published_at")
    if not stamp:
        published = datetime.now(CN_TZ) - timedelta(hours=float(card.get("age") or 0))
        stamp = published.strftime("%Y-%m-%d %H:%M")
    return str(stamp), str(card["id"])


@lru_cache(maxsize=1)
def _channel_taxonomy():
    from .taxonomy import load_taxonomy

    return load_taxonomy()


def _shared_channels(item: dict[str, Any], channels: dict[str, dict[str, Any]]) -> list[str]:
    """Run the same rules as the worker, including topics, regions and exclusions.

    A shared article can belong to several channels without making its entire
    source channel-only. Never infer a dedicated mount from this match.
    """
    from .channels.engine import match_signal
    from .taxonomy import tag_text

    title = f"{item.get('title') or ''} {item.get('cn') or item.get('title_zh') or ''}".strip()
    summary = str(item.get("summary") or item.get("why") or "")
    tags = tag_text(title, summary, _channel_taxonomy(), max_evidence=0)
    signal = {
        "source_id": _source_id_for_item(item) or _seed_source_ids().get(item.get("source", ""), ""),
        "title": title,
        "summary": summary,
        "topics": tags["topics"] + [{"id": key} for key in item.get("tax_topics", [])],
        "entities": tags["entities"],
        "regions": ",".join(tags["regions"]),
        "content_type": item.get("cat", "article"),
    }
    return [key for key, channel in channels.items() if channel["rules"] and match_signal(channel, signal)]


class ChannelArchive:
    """Read the rolling archive from the collection, independently of the platform page limit.

    The snapshot lock serializes reads. Keep only public channel cards in memory
    and overlap the recent window so records never fall between refreshes.
    """

    def __init__(self) -> None:
        self.cards: list[dict[str, Any]] = []
        self.next_check = 0.0

    def read(self, conn, dedicated, channels, days: int) -> list[dict[str, Any]]:
        now = datetime.now(CN_TZ)
        if time.monotonic() >= self.next_check:
            end = now.replace(tzinfo=None) - timedelta(days=days) + timedelta(hours=2)
            start = now.replace(tzinfo=None) - timedelta(days=ARCHIVE_DAYS)
            try:
                with conn.cursor() as cur:
                    self.cards = self._load(cur, start, end, dedicated, channels)
                self.next_check = time.monotonic() + 3600
            except Exception as exc:
                log.warning("channel history unavailable: %s", type(exc).__name__)
                self.next_check = time.monotonic() + 120
        return [{**card, "age": _baked_age(card, now)} for card in self.cards]

    @staticmethod
    def _load(cur, start, end, dedicated, channels):
        # Stream metadata, never the article bodies or the full media field.
        # The old window uses the deterministic AI gate, without starting
        # thousands of model requests on the first visit after a deploy.
        cur.execute(
            f"SELECT {COLS} FROM records WHERE table_key='条目表' AND {PUBLIC_SCOPE} "
            "AND updated_at >= %s AND updated_at < %s "
            "ORDER BY updated_at DESC LIMIT 15000",
            (start, end),
        )
        buckets: dict[str, list[dict[str, Any]]] = {}
        now_ms = int(time.time() * 1000)
        for row in _card_rows(cur):
            item = _row(row)
            if not item or _suppressed_article(item) or not (item["cn"] or item["summary"] or item["why"]):
                continue
            mounted = _dedicated_channels(item, dedicated, channels)
            if mounted is None and not _gate_bands(item)[0]:
                continue
            matches = mounted if mounted is not None else _shared_channels(item, channels)
            if not matches:
                continue
            card = _article_entry(item, now_ms, mounted)
            if card["age"] > ARCHIVE_DAYS * 24:
                continue
            card.update(channelOnly=True, channelIds=matches)
            for cid in matches:
                bucket = buckets.setdefault(cid, [])
                bucket.append(card)
                if len(bucket) > CHANNEL_LIMIT * 2:
                    bucket.sort(key=_channel_order, reverse=True)
                    del bucket[CHANNEL_LIMIT:]
        saved = {}
        for bucket in buckets.values():
            for card in sorted(bucket, key=_channel_order, reverse=True)[:CHANNEL_LIMIT]:
                saved[card["id"]] = card
        return list(saved.values())


def live_articles(
    days: int = 3,
    per_cat: int = 90,
    *,
    conn=None,
    dedicated: dict[str, list[str]] | None = None,
    channels: dict[str, dict[str, Any]] | None = None,
    settings: Settings | None = None,
    fail_on_error: bool = False,
) -> list[dict[str, Any]]:
    """Snapshot-shaped articles from the newest records, one platform per story.

    Records from channel-only sources carry their channel ids in ``dedicated``
    so the platform feed can skip them; a record its channel's rules reject
    stays out of the snapshot entirely. Shared-source records face the
    platform's AI relevance gate.
    """
    own = conn is None
    conn = conn or connect()
    if conn is None:
        return []
    if dedicated is None or channels is None:
        seed_dedicated, seed_channels = _dedicated_rules()
        dedicated = dedicated if dedicated is not None else seed_dedicated
        channels = channels if channels is not None else seed_channels
    try:
        # updated_at is Beijing wall time; the window must not follow the
        # container clock (UTC), or the newest eight hours drop out
        end = datetime.now(CN_TZ).replace(tzinfo=None, microsecond=0) + timedelta(minutes=1)
        start = end - timedelta(days=max(1, days))
        with conn.cursor() as cur:
            rows = _fetch(cur, start, end)

        now_ms = int(time.time() * 1000)
        candidates: list[tuple[dict[str, Any], list[str] | None]] = []
        for item in sorted(rows, key=lambda it: it["published_ms"], reverse=True):
            if _suppressed_article(item):
                continue
            # a story the analysis never wrote up in Chinese has nothing to show on a card
            if not (item["cn"] or item["summary"] or item["why"]):
                continue
            mounted = _dedicated_channels(item, dedicated, channels)
            if mounted is not None and not mounted:
                continue
            candidates.append((item, mounted))
        # channel-only stories bypass the platform's AI relevance gate
        gated = {
            item["id"]
            for item in gate_records([it for it, m in candidates if m is None], settings)
        }
        seen_cats: Counter = Counter()
        articles: list[dict[str, Any]] = []
        for item, mounted in candidates:
            if mounted is None and item["id"] not in gated:
                continue
            cat = item["cat"]
            matches = mounted or _shared_channels(item, channels)
            overflow = seen_cats[cat] >= per_cat
            if overflow and not matches:
                continue
            card = _article_entry(item, now_ms, mounted)
            card["channelIds"] = matches
            if overflow:
                card["channelOnly"] = True
            elif not mounted:
                seen_cats[cat] += 1
            articles.append(card)

        return articles
    except Exception as exc:  # noqa: BLE001 - the baked snapshot stands
        log.warning("live article query failed: %s", type(exc).__name__)
        if fail_on_error:
            raise
        return []
    finally:
        if own:
            conn.close()


_stocks_cache: tuple[float, dict[str, Any]] | None = None
STOCKS_TTL = 300


def market_stocks() -> dict[str, Any]:
    """The board's quotes and series, baked so a static mirror renders the same cards."""
    global _stocks_cache
    if _stocks_cache and time.time() - _stocks_cache[0] < STOCKS_TTL:
        return _stocks_cache[1]
    from .stocks import market_quotes

    data: dict[str, Any] = {}
    for market in ("us", "cn", "hk"):
        try:
            payload = market_quotes(market)
        except Exception as exc:  # noqa: BLE001 - a missing market is not fatal
            log.warning("market quotes failed for %s: %s", market, type(exc).__name__)
            continue
        if payload.get("stocks"):
            data[market] = payload
    if data:
        _stocks_cache = (time.time(), data)
    return data


def _carry_channels(
    channels: list[dict[str, Any]],
    merged: list[dict[str, Any]],
    baked: list[dict[str, Any]],
    live: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Reconcile the original archive with current rule matches before taking the newest 200."""
    baked_by_id = {a["id"]: a for a in baked if isinstance(a, dict)}
    by_id = {a["id"]: a for a in merged}
    live_by_url = {a["url"]: a["id"] for a in live if a.get("url")}
    active = {a["id"] for a in live if "channelIds" in a}
    memberships: dict[str, list[str]] = {}
    for article in merged:
        for cid in article.get("dedicated") or article.get("channelIds") or []:
            memberships.setdefault(cid, []).append(article["id"])
    out = []
    for channel in channels:
        if not isinstance(channel, dict):
            continue
        cid = channel.get("id")
        ids: dict[str, None] = {}
        for old_id in channel.get("items") or []:
            replacement = live_by_url.get(baked_by_id.get(old_id, {}).get("url"))
            rid = old_id if old_id in by_id else replacement
            if not rid or rid not in by_id or rid in active:
                continue
            owners = by_id[rid].get("dedicated")
            if not owners or cid in owners:
                ids[rid] = None
        ids.update(dict.fromkeys(memberships.get(cid, [])))
        # Very old exports omit age. Keep those positions stable while sorting
        # all dated cards, so an unknown date never pushes a new story down.
        dated = iter(sorted((rid for rid in ids if by_id[rid].get("age") is not None),
                            key=lambda rid: _channel_order(by_id[rid]), reverse=True))
        ordered = [next(dated) if by_id[rid].get("age") is not None else rid for rid in ids]
        visible, seen = [], set()
        for rid in ordered:
            url = by_id[rid].get("url") or rid
            if url not in seen:
                visible.append(rid)
                seen.add(url)
        visible = visible[:CHANNEL_LIMIT]
        weekly = sum(float(by_id[rid].get("age") or 0) <= 168 for rid in visible)
        out.append({**channel, "items": visible, "weekly": weekly})
    return out


def _baked_age(article: dict[str, Any], now: datetime) -> float:
    """A baked card's age freezes at bake time; recompute it from its publish time."""
    stamp = article.get("published_at")
    try:
        published = datetime.strptime(str(stamp), "%Y-%m-%d %H:%M").replace(tzinfo=CN_TZ)
    except (TypeError, ValueError):
        return round(float(article.get("age") or 0.0), 1)
    return round(max(0.0, (now - published).total_seconds() / 3600), 1)


def merge_snapshot(
    base: dict[str, Any] | None,
    *,
    days: int = 3,
    static: bool = False,
    settings: Settings | None = None,
    archive: ChannelArchive | None = None,
) -> dict[str, Any] | None:
    """The baked workbench snapshot with live records merged into its feeds.

    ``static`` also bakes the market series and the brief's out-of-window
    articles (with their logos) into the document; reader payloads stay
    separate and load per story, so the initial download stays small.
    """
    if not isinstance(base, dict):
        return None
    conn = connect()
    if conn is None:
        return None
    dedicated, channel_rules = _dedicated_rules(base)
    try:
        try:
            articles = live_articles(
                days=days, conn=conn, dedicated=dedicated, channels=channel_rules,
                settings=settings, fail_on_error=True,
            )
        except Exception:
            # A failed recent query must not publish an older archive as a
            # successful fresh snapshot. The caller retains its last good copy.
            return None
        board = daily_board(conn=conn, dedicated=set(dedicated), settings=settings)
        # the brief can cite records older than the feed window; the static
        # mirror needs those rows as articles so the scoreboard can resolve them
        if static and board and board.get("live"):
            known = {article["id"] for article in articles}
            missing = [item["id"] for item in board.get("top") or [] if item["id"] not in known]
            if missing:
                with conn.cursor() as cur:
                    extras = {item["id"]: item for item in _fetch_ids(cur, missing[:50])}
                now_ms = int(time.time() * 1000)
                for record_id in missing:
                    item = extras.get(record_id)
                    if not item:
                        continue
                    mounted = _dedicated_channels(item, dedicated, channel_rules)
                    if mounted is not None and not mounted:
                        continue
                    articles.append(_article_entry(item, now_ms, mounted))
        if archive is not None and days < ARCHIVE_DAYS:
            older = archive.read(conn, dedicated, channel_rules, days)
            # A baked reader can be the only full copy of a historical story.
            # Keep it available if its archive card is also in the collection.
            existing = [a for a in base.get("articles") or [] if isinstance(a, dict) and a.get("view")]
            seen = {a["id"] for a in articles + existing}
            urls = {a["url"] for a in articles + existing if a.get("url")}
            for card in older:
                if card["id"] in seen or card["url"] in urls or card["age"] > ARCHIVE_DAYS * 24:
                    continue
                articles.append(card)
                seen.add(card["id"])
                if card["url"]:
                    urls.add(card["url"])
    finally:
        conn.close()
    if not articles and not (board and board.get("live")):
        return None

    snapshot = dict(base)
    live_urls = {a["url"] for a in articles if a.get("url")}
    live_ids = {a["id"] for a in articles}
    baked = snapshot.get("articles") if isinstance(snapshot.get("articles"), list) else []
    now = datetime.now(CN_TZ)
    historical: list[dict[str, Any]] = []
    for article in baked:
        if not isinstance(article, dict):
            continue
        if _suppressed_article(article):
            continue
        if article.get("id") in live_ids or article.get("url") in live_urls:
            continue
        normalized = _baked_dedicated_article(article, dedicated, channel_rules)
        if normalized is None:
            continue
        if not _baked_card_ok(normalized):
            continue
        historical.append({**normalized, "age": _baked_age(normalized, now), "readerOrigin": "snapshot"})
    merged = articles + historical
    snapshot["articles"] = merged
    snapshot["generated_at"] = now_iso()
    snapshot["snapshot_date"] = datetime.now(CN_TZ).strftime("%Y-%m-%d")
    counts = dict(snapshot.get("counts") or {})
    snapshot["counts"] = counts

    # a channel-only story lives on its channel page: carry the live cards into
    # those feeds, and drop baked ids whose card the merge replaced
    snapshot["channels"] = _carry_channels(
        snapshot.get("channels") or [], merged, baked, articles
    )

    archived = {rid for channel in snapshot["channels"] for rid in channel["items"]}
    snapshot["articles"] = [a for a in merged if not a.get("channelOnly") or a["id"] in archived]
    counts["signals"] = len(snapshot["articles"])

    if board and board.get("live"):
        top = []
        for item in board.get("top") or []:
            top.append(
                {
                    "id": item["id"],
                    "score": item["score"],
                    "why": item["why"],
                    "sources": (
                        [
                            {
                                "name": item["source"],
                                "mark": item["source"][:1],
                                "tone": _tone(item["source"]),
                                "logo": item.get("logo"),
                            }
                        ]
                        if item.get("source")
                        else []
                    ),
                }
            )
        snapshot["daily"] = {
            "date": board["date"],
            "source": "brief" if board.get("source") == "brief" else "records",
            "demo": False,
            "hot": [item for item in board.get("hot") or [] if item.get("id") not in SUPPRESSED_ARTICLE_IDS],
            "keywords": board.get("keywords") or [],
            "top": [item for item in top if item.get("id") not in SUPPRESSED_ARTICLE_IDS],
            "stocks": [],
            "today_count": board.get("count") or 0,
        }
    blocked = {a["id"] for a in merged if a.get("dedicated")} | SUPPRESSED_ARTICLE_IDS
    daily = dict(snapshot.get("daily") or {})
    for section in ("top", "hot"):
        if section in daily:
            daily[section] = [
                row for row in daily[section]
                if row.get("id") not in blocked and not _in_sources(row, set(dedicated))
                and not any(src.get("name") in dedicated for src in row.get("sources") or [])
            ]
    snapshot["daily"] = daily
    if static and (stocks := market_stocks()):
        snapshot["stocks"] = stocks
    return snapshot
