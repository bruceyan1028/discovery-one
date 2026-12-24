"""Discover AI devices in public launch feeds, hardware news and live crowdfunding.

The weekly store/price checker has no role here. Provider IDs bind event dates,
media and interaction counts to the same release, even on multi-product pages.
"""

from __future__ import annotations

import json
import logging
import re
import urllib.request
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from http.client import HTTPException
from typing import TYPE_CHECKING, Any
from urllib.error import HTTPError
from urllib.parse import quote, urlsplit
from xml.etree import ElementTree
from zoneinfo import ZoneInfo

if TYPE_CHECKING:
    from bs4 import BeautifulSoup, SoupStrainer

log = logging.getLogger(__name__)
Row = dict[str, Any]
Fetch = Callable[[str], bytes]
DAYS = 30
CN = timezone(timedelta(hours=8))
PACIFIC = ZoneInfo("America/Los_Angeles")
GREEN = "https://greenfunding.jp"
GREEN_FEED = GREEN + "/portals/search?category_id=55"
PH_FEEDS = ("hardware", "wearables", "robots")
DIGITAL_FEEDS = ("", "geek", "elec", "camera", "audio", "smartwatch")
CHINA_FEEDS = (
    "眼镜", "智能眼镜", "AI眼镜", "AI耳机", "智能戒指", "AI硬件", "智能穿戴", "陪伴机器人", "AI玩具",
    "机器人", "人形机器人", "具身智能", "扫地机器人", "运动相机",
    "无人机", "大疆", "机器狗", "智能手表", "智能硬件", "迷你主机",
)
PROVIDERS = {"ph": "Product Hunt", "it": "IT之家", "gf": "GREEN FUNDING"}
IMAGES = {
    "ph-files.imgix.net": "/",
    "images.greenfunding.jp": "/store/",
    "img.ithome.com": "/newsuploadfiles/",
}
NETWORK_ERRORS = (OSError, HTTPException, ValueError, ElementTree.ParseError)


def fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "DiscoveryOne/1.0 (+https://discovery-one.modelbest.co)"})
    with urllib.request.urlopen(request, timeout=6) as response:
        data = response.read(1_000_001)
    if not data or len(data) > 1_000_000:
        raise ValueError("Invalid hardware response size")
    return data


@contextmanager
def _html(page: bytes, only: SoupStrainer | None = None) -> Iterator[BeautifulSoup]:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(page, "html.parser", from_encoding="utf-8", parse_only=only)
    try:
        yield soup
    finally:
        soup.clear(decompose=True)


def _text(value: Any, limit: int = 240) -> str:
    return " ".join(value.split())[:limit] if isinstance(value, str) else ""


def _image(url: Any) -> str:
    if not isinstance(url, str) or len(url) > 1200 or not url.startswith("https://"):
        return ""
    parts = urlsplit(url)
    if parts.netloc not in IMAGES or not parts.path.startswith(IMAGES[parts.netloc]):
        return ""
    if ".." in parts.path or parts.fragment or re.search(r"[\\\s]", url):
        return ""
    if parts.netloc == "ph-files.imgix.net" and parts.query == "auto=format":
        return url + "&w=960&fit=max"
    return url


def _date(value: str, now: datetime) -> bool:
    try:
        stamp = datetime.fromisoformat(value)
        return now - timedelta(days=DAYS) <= stamp <= now
    except (TypeError, ValueError):
        return False


def _number(value: Any) -> bool:
    return type(value) is int and 0 <= value < 1_000_000_000


# Match a physical form factor in addition to the category tag. For example,
# the hardware and robotics feeds also list SDKs, simulators and design tools.
DEVICES = (
    ("智能戒指", r"\bring\b|指輪|リング|戒指"),
    ("智能眼镜", r"\bglasses\b|グラス|眼镜|AI\s*镜片"),
    ("智能音频", r"\b(?:earbuds?|headphones?|earphones?|speaker)\b|ヘッドホン|イヤホン|耳机|音箱"),
    ("佩戴式设备", r"\b(?:pendant|wearable|watch|wristband|pin|necklace|charm)\b|挂坠|胸针|智能手表|腕带"),
    ("记录与翻译", r"\b(?:recorder|translator|notetaker)\b|レコーダー|翻訳機|录音(?:笔|卡)|翻译机"),
    ("摄影与创作", r"\b(?:drone|camera|gimbal)\b|云台|无人机|相机|摄像头"),
    ("智能机器人", r"\b(?:robot|robotic|humanoid)\b|ロボット|机器人|机器狗"),
    ("AI 终端", r"智能体主机|(?:AI|智能体)\s*(?:终端|工作站|边缘计算盒)|\bAI (?:hub|workstation)\b"),
    ("办公设备", r"AI\s*(?:鼠标|键盘|会议机|办公本)|录音鼠标"),
    ("随身助手", r"\b(?:pocket (?:AI )?companion|kiosk|smart toy|smart display)\b|AI\s*玩具|智能终端"),
)
_AI = re.compile(
    r"\b(?:ai|claude|codex|llm|gpt|agent|transcri\w+|dictation)\b|records? meetings|remembers your"
    r"|Gemini|ChatGPT|AI[ア-ン一-龥]|人工智能|智能[眼戒]|(?:视觉|动态|自动|人物|目标|主体)[跟追]踪"
    r"|[跟追]拍|避障|语音(?:助手|控制)|大模型|机器人|机器狗", re.I
)


def _category(text: str) -> str:
    return next((label for label, pattern in DEVICES if re.search(pattern, text, re.I)), "")


def _post_candidates(xml: bytes, now: datetime, topic: str) -> dict[str, Row]:
    if b"<!DOCTYPE" in xml.upper():
        raise ValueError("invalid Atom document")
    root = ElementTree.fromstring(xml)
    entries = root.findall("{*}entry")
    if not entries:
        raise ValueError("empty launch feed")
    found = {}
    for item in entries:
        post = (item.findtext("{*}id") or "").split("/")[-1]
        name = _text(item.findtext("{*}title"), 100)
        link = item.find("{*}link")
        url = link.get("href", "") if link is not None else ""
        if not name or not re.fullmatch(r"[0-9]{1,12}", post) or not re.fullmatch(
            r"https://www\.producthunt\.com/products/[a-z0-9-]+(?:/launches/[a-z0-9-]+)?/?", url
        ):
            continue
        # Atom's 'updated' field also changes when an old post receives a comment.
        if not _date(item.findtext("{*}published") or "", now):
            continue
        content = item.findtext("{*}content") or ""
        tagline = _text(re.sub("<[^>]*>", " ", content.split("</p>")[0]))
        if not tagline:
            continue
        text = f"{name} {tagline}"
        if re.search(
            r"\b(?:mcp|sdk|simulator|simulations?|app for|browser|control robots|for hardware|training app"
            r"|building hardware|assets|plugin|software|framework|firmware|drivers?|update for|DIY|server|OS)\b",
            text, re.I,
        ):
            continue
        category = _category(text)
        if not category and topic != "wearables":
            continue
        if not category and not re.search(r"\b(?:Claude|Codex|AI)\b", tagline, re.I):
            continue
        found[post] = {"name": name, "url": url, "headline": tagline, "category": category}
    return found


def _launch(blob: bytes, post_id: str, candidate: Row, now: datetime) -> Row | None:
    match = re.search(rb'<script[^>]+id="__NEXT_DATA__"[^>]*>(.*?)</script>', blob, re.S)
    if not match:
        raise ValueError("missing launch metadata")
    post = json.loads(match[1])["props"]["pageProps"]["post"]
    if str(post.get("id")) != post_id or _text(post.get("name")).casefold() != candidate["name"].casefold():
        return None
    topics = {item.get("name") for item in post.get("topics") or [] if isinstance(item, dict)}
    category = candidate["category"]
    if not category and "Wearables" in topics and "Artificial Intelligence" in topics:
        category = "佩戴式设备"
    if not category or not ("Artificial Intelligence" in topics or _AI.search(candidate["headline"])):
        return None
    # Hunted.Space exposes Product Hunt's featured time in Pacific wall time.
    if not post.get("featuredAt"):
        return None
    stamp = datetime.fromisoformat(post["featuredAt"])
    if not stamp.tzinfo:
        stamp = stamp.replace(tzinfo=PACIFIC)
    if not _date(stamp.isoformat(), now):
        return None
    votes, comments = post.get("votesCount"), post.get("commentsCount")
    if not _number(votes) or not _number(comments):
        return None
    gallery = [
        url for item in post.get("media") or [] if isinstance(item, dict)
        and item.get("type") == "image" and (url := _image(item.get("url")))
    ]
    image = _image((post.get("thumbnail") or {}).get("url"))
    return {
        **candidate, "id": f"ph-{post_id}", "category": category,
        "publishedAt": stamp.isoformat(), "event": "平台发布", "votes": votes, "comments": comments,
        "image": image or next(iter(gallery), ""), "gallery": gallery[:4],
        "metricsUrl": f"https://hunted.space/dashboard/{post_id}",
    }


def product_hunt(get: Fetch, now: datetime) -> list[Row]:
    candidates = {}
    for topic in PH_FEEDS:
        try:
            candidates.update(_post_candidates(get(f"https://www.producthunt.com/feed?category={topic}"), now, topic))
        except NETWORK_ERRORS:
            log.info("Unavailable launch feed: %s", topic)
    rows = []
    for post_id, candidate in list(candidates.items())[:24]:
        try:
            row = _launch(get(f"https://hunted.space/dashboard/{post_id}"), post_id, candidate, now)
        except (*NETWORK_ERRORS, KeyError, TypeError, AttributeError):
            continue
        if row:
            rows.append(row)
    if not rows:
        raise ValueError("no confirmed launch events")
    return rows


_RELEASE = re.compile(r"发布|推出|开售|上架|预售|开卖|上市|发售|开启众筹|开放预订|登陆.{1,6}市场")
_SKIP = re.compile(
    r"曝光|爆料|消息称|将于|将推|将发|即将|预计|推迟|延期|预告|有望|内测|招募|升级包|发布会|发布计划|定档|预热"
    r"|\d+\s*月\s*\d+\s*日(正式)?发布|新版|更新|固件|降价|促销|大促|优惠|补贴|历史低价|新低|增距镜|套装|配件|配色|联名款|发售日期"
    r"|典藏版|纪念版|限定版|功率放大器|(?:发布|推出).{0,48}(?:框架|指引|白皮书|指导意见|行业规范|行业标准)"
    r"|(?:国标|行业标准|指南)(?:正式)?发布|发布[^，。：]{1,40}技术(?:[，。：]|$)"
    r"|推出.{0,20}版本|将上架|将开售|即将亮相|渲染|谍照|传闻|专利|概念机|原型|融资|收购|量产计划|获得认证|适配|榜单|芯片|开源框架|模型|系统发布"
    r"|技术发布|推出.{0,26}功能|软件|插件|开发包|SDK|[军战警]|武器|枪|医用|手术|工业", re.I
)


def _reports(page: bytes, now: datetime) -> dict[str, Row]:
    from bs4 import SoupStrainer

    found = {}
    with _html(page, SoupStrainer("li")) as soup:
        for text in soup.select(".c[data-ot]"):
            link = text.select_one("a.title[href]")
            date = text["data-ot"]
            if not link or not _date(date, now):
                continue
            m = re.fullmatch(r"https://www\.ithome\.com/(\d{1,3})/(\d{3})/(\d{3})\.htm", link["href"])
            headline = _text(link.get_text())
            excerpt = text.select_one(".m")
            desc = _text(excerpt.get_text()) if excerpt else ""
            category = _category(headline)
            launch = _RELEASE.search(headline)
            if not (m and category and launch and _AI.search(headline + " " + desc)):
                continue
            if _SKIP.search(headline) or re.search(r"医疗器械|原型机|将于.{0,10}展示|将在.{0,28}演示", desc):
                continue
            # Price prefixes and leading marketing phrases are not device names.
            first = re.split("[，。：！]", headline)[0]
            first = re.sub(r"^[\d,.]+\s*元(?:起)?\s*", "", first)
            name = _text(_RELEASE.sub(" ", re.sub("正式|全新|最新款|新款|今日", "", first)), 70)
            # Headlines may lead with height or weight and put the actual model in quotes.
            if model := re.search(r"机器人[“「]([^”」]{2,40})[”」]", headline):
                name = model[1]
            if len(name) < 3:
                continue
            news_id = "".join(m.groups())
            thumb = text.find_parent("li").select_one("img[data-original]")
            found[news_id] = {
                "id": "it-" + news_id, "name": name, "headline": headline, "category": category,
                "summary": re.sub(r"#", "", desc).strip() or headline,
                "url": link["href"], "publishedAt": datetime.fromisoformat(date).isoformat(timespec="seconds"),
                "event": "预售报道" if re.search("预售|众筹|预订", headline + desc) else "新品报道",
                "image": _image(thumb.get("data-original")) if thumb else "",
            }
    return found


def _known_gallery(row: Row, previous: dict[str, Row] | None) -> bool:
    saved = (previous or {}).get(row["id"], {})
    return bool(saved.get("gallery") and saved.get("name") == row["name"]
                and saved.get("url") == row["url"] and saved.get("image") == row.get("image"))


def _topic_urls(tag: str) -> tuple[str, ...]:
    # Some edge caches only serve the lower-case percent escapes from the
    # canonical link, or the slashless slug. Keep literal "AI" unchanged.
    slug = quote(tag)
    canonical = re.sub(r"%[0-9A-F]{2}", lambda m: m[0].lower(), slug)
    base = "https://www.ithome.com/tags/"
    return base + slug + "/", base + canonical + "/", base + slug


def ithome(get: Fetch, now: datetime, previous: dict[str, Row] | None = None) -> list[Row]:
    pages: list[tuple[str, ...]] = [(f"https://digi.ithome.com/{section}",) for section in DIGITAL_FEEDS]
    pages.extend(_topic_urls(tag) for tag in CHINA_FEEDS)
    items: dict[str, Row] = {}
    for urls in pages:
        for url in urls:
            try:
                items.update(_reports(get(url), now))
            except HTTPError as exc:
                if exc.code == 404:
                    continue
            except NETWORK_ERRORS:
                pass
            break
    if not items:
        raise ValueError("no current device reports")
    rows = sorted(items.items(), key=lambda pair: pair[1]["publishedAt"], reverse=True)[:24]
    for news_id, row in rows:
        try:
            blob = get(f"https://cmt.ithome.com/api/comment/count?newsid={news_id}")
            match = re.search(rb"innerHTML\s*=\s*['\"](\d{1,8})['\"]", blob)
            if match:
                row["comments"] = int(match[1])
        except NETWORK_ERRORS:
            pass
        if _known_gallery(row, previous):
            continue
        try:
            with _html(get(row["url"])) as article:
                row["gallery"] = [
                    url for img in article.select(".post_content img[data-original]") if (url := _image(img["data-original"]))
                ][:4]
        except NETWORK_ERRORS:
            pass
    return [row for _, row in rows]


def green_funding(get: Fetch, now: datetime, previous: dict[str, Row] | None = None) -> list[Row]:
    """Only active AI-tagged campaigns count. The countdown is not a launch date."""
    rows = []
    with _html(get(GREEN_FEED)) as soup:
        titles = soup.select(".m-projects__card__about-title")
        if not titles:
            raise ValueError("unrecognized crowdfunding page")
        recognizable = 0
        for title in titles:
            card = title.find_parent("a", href=True)
            if not card or not (match := re.fullmatch(r"/[a-zA-Z0-9_-]+/projects/(\d+)", card["href"])):
                continue
            headline = _text(title.get_text())
            category = _category(headline)
            counts = card.select_one(".m-projects__card__information-footer")
            if not counts:
                continue
            stats = re.search(r"([\d,]+)\s*人\s*([\d,]+)\s*(日|時間|分)", counts.get_text(" ", strip=True))
            if stats or "終了" in counts.get_text():
                recognizable += 1
            if not stats or not category or "終了" in counts.get_text():
                continue
            backers = int(stats[1].replace(",", ""))
            if not _number(backers) or backers == 0:
                continue
            # Do not advertise continued availability past the last observation.
            ttl = int(stats[2].replace(",", "")) * {"日": 86400, "時間": 3600, "分": 60}[stats[3]]
            if ttl <= 0:
                continue
            amount = card.select_one(".m-projects__card__information-amount")
            quoted = re.findall(r"[「『]([^」』]{2,55})[」』]", headline)
            image = card.select_one(".m-projects__card__image img[src]")
            row = {
                "id": "gf-" + match[1], "url": GREEN + card["href"], "category": category,
                "name": quoted[-1] if quoted else headline.rstrip("。").split("。")[-1][:55],
                "headline": headline, "event": "在筹项目", "backers": backers,
                "expiresAt": (now + timedelta(seconds=min(86400, ttl))).isoformat(timespec="seconds"),
                "image": _image(image["src"]) if image else "",
            }
            ribbon = card.select_one(".m-projects__card__image-ribbon")
            if ribbon and ribbon.get_text(strip=True) == "NEW":
                row["event"] = "新上架众筹"
            if amount and (value := re.search(r"[0-9][0-9,]*", amount.get_text())):
                row["pledgedJpy"] = int(value[0].replace(",", ""))
            if row["name"]:
                rows.append(row)
        if not recognizable:
            raise ValueError("missing crowdfunding figures")
    for row in rows:
        if not _known_gallery(row, previous):
            try:
                with _html(get(row["url"])) as page:
                    row["gallery"] = list(dict.fromkeys(
                        src for img in page.select(".project-content img[src]")
                        if (src := _image(img["src"])) and src != row["image"]
                    ))[:3]
            except NETWORK_ERRORS:
                pass
        elif (previous or {})[row["id"]].get("publishedAt"):
            continue
        # A dated, explicit launch announcement can also join the latest list.
        # Ordinary campaign updates (funding milestones, delivery) never qualify.
        try:
            with _html(get(row["url"] + "/activities")) as page:
                for activity in reversed(page.select(".project_activity")):
                    title = activity.select_one("h2.title a[href]")
                    stamp = activity.select_one(".project_activity-created_at")
                    if not stamp or not title or not re.search(r"本日(?:より)?(?:公開|開始)|本日.{0,8}スタート", title.text):
                        continue
                    if not re.fullmatch(re.escape(urlsplit(row["url"]).path) + r"/activities/\d+", title["href"]):
                        continue
                    dt = datetime.strptime(stamp.text.strip(), "%Y/%m/%d %H:%M").replace(
                        tzinfo=timezone(timedelta(hours=9))
                    )
                    if _date(dt.isoformat(), now):
                        row.update(publishedAt=dt.isoformat(), event="众筹启动", metricsUrl=GREEN + title["href"])
                    break
        except NETWORK_ERRORS:
            pass
    return rows
