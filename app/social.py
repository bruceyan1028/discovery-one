"""Heuristic gates for X posts: hard filter, ranking score, per-run cap.

X collection is the noisiest path — a whitelisted account still retweets
noise, posts one-liners or pushes giveaways. This module keeps only posts
that say something (a link, a number, or a real sentence), scores what
survives so a quiet account cannot flood the board, and caps each account's
per-run intake (P0 5, others 2 by default).
"""

from __future__ import annotations

import re
from typing import Any

from .collectors import RawItem
from .config import Settings

URL = re.compile(r"https?://\S+|www\.\S+|\bt\.co/\S+")
MENTION = re.compile(r"@\w+")
NOISE = re.compile(
    r"giveaway|招聘|报名|生日|抽奖|空投|最后机会|求转发|关注我|福利|"
    r"hiring|webinar registration|follow (me|us)|retweet to win",
    re.IGNORECASE,
)
EVENT = re.compile(
    r"发布|上线|开源|权重|定价|涨价|降价|漏洞|许可|融资|收购|推出|更新|"
    r"\brelease|\blaunch|\bopen[- ]sourc|\bpric|\bvulnerab|\blicen[cs]e|"
    r"\bfunding|\bacquir|\bannounc|benchmark|\bsota\b|\bpaper|"
    r"\bapi\b",
    re.IGNORECASE,
)
TECH = re.compile(
    r"\bai\b|llm|agent|reasoning|multimodal|inference|training|"
    r"模型|智能体|推理|多模态|训练|算力|\bgpu\b|chip",
    re.IGNORECASE,
)


def own_text(item: RawItem) -> str:
    """The post's own words: links and @mentions do not count as content."""
    text = MENTION.sub(" ", URL.sub(" ", item.summary or item.title or ""))
    return " ".join(text.split())


def keep_item(item: RawItem, settings: Settings) -> bool:
    own = own_text(item)
    has_link = bool(URL.search(item.summary or ""))
    has_digits = bool(re.search(r"\d", own))
    if len(own) < settings.x_min_chars and not has_link and not has_digits:
        return False
    if NOISE.search(own) and not EVENT.search(own):
        return False
    return True


def priority_of(source: dict[str, Any]) -> str:
    config = source.get("config") or {}
    value = str(config.get("priority") or "").lower()
    return value if value in {"p0", "p1"} else "p0"


def score_item(item: RawItem, priority: str) -> int:
    text = f"{item.title or ''}\n{item.summary or ''}"
    score = {"p0": 20, "p1": 12}.get(priority, 6)
    if EVENT.search(text):
        score += 25
    elif TECH.search(text):
        score += 18
    else:
        score += 8
    if URL.search(item.summary or ""):
        score += 8
    if re.search(r"\d", own_text(item)):
        score += 6
    return min(100, score)


def cap_for(source: dict[str, Any], settings: Settings) -> int:
    config = source.get("config") or {}
    if config.get("daily_cap") is not None:
        return max(0, int(config["daily_cap"]))
    return settings.x_daily_cap_p0 if priority_of(source) == "p0" else settings.x_daily_cap


def filter_items(items: list[RawItem], source: dict[str, Any], settings: Settings) -> list[RawItem]:
    priority = priority_of(source)
    kept = [item for item in items if keep_item(item, settings)]
    kept.sort(key=lambda item: score_item(item, priority), reverse=True)
    return kept[: cap_for(source, settings)]
