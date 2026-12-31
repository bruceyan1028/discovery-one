"""Resolve public marks and galleries after the reading export strips API paths."""

import hashlib
import json
import re
import sys
import urllib.request
from http.client import HTTPException
from pathlib import Path
from urllib.parse import urlsplit

from app.assets import ALLOWED_IMAGE_HOSTS, LOCAL_LOGOS, MEDIA_SUFFIX, AssetError, _download, _local_media
from app.boards import (
    BENCHMARK_ORG_DOMAINS,
    CREATOR_DOMAINS,
    PACKAGED_SNAPSHOTS,
    _funding_logos,
    _product_marks,
)
from scripts.reading_edition import save

SOURCE_FILES = {
    "量子位": "qbitai.png",
    "JMLR": "jmlr.ico",
    "TechWeb": "techweb-com-cn.png",
    "钛媒体": "tmtpost-com.png",
    "智东西": "zhidx-wechat.png",
    "法治日报": "legaldaily-com-cn.ico",
    "The Astana Times": "astanatimes-com-feed.ico",
    "e27": "e27-co-index-wp-php-feed.ico",
    "Meta Newsroom AI": "meta-newsroom-ai.ico",
    "商法CBLJ": "law-asia-china.ico",
    "Stanford HAI News": "stanford-hai.ico",
    "LegalTech Watch": "legaltechwatch-com.ico",
}


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def sources(root):
    data = root / "data"
    logos = {}
    for path in sorted((data / "articles").glob("*.json")):
        rows = read(path)
        for row in rows:
            host = (urlsplit(row["url"]).hostname or "").removeprefix("www.")
            host = {"en.apa.az": "apa.az", "kz.kursiv.media": "kursiv.media"}.get(host, host)
            name = row["source"]
            file = SOURCE_FILES.get(name, host + ".png")
            if not row.get("logo") and (root / "logos/sources" / file).is_file():
                row["logo"] = "logos/sources/" + file
            if row.get("logo"):
                logos[name] = row["logo"]
        save(path, rows)
    path = data / "discovery-one.json"
    snap = read(path)
    for card in snap["articles"]:
        if not card.get("logo"):
            card["logo"] = logos.get(card["source"])
    for item in snap["daily"]["top"]:
        for source in item.get("sources", []):
            if not source.get("logo"):
                source["logo"] = logos.get(source["name"])
    save(path, snap)
    # past days' boards use the same source marks as the split feeds
    for path in sorted((data / "daily").glob("*.json")):
        board = read(path)
        for item in board.get("top", []):
            if not item.get("logo"):
                item["logo"] = logos.get(item.get("source")) or ""
        save(path, board)


def news_images(row):
    """New hardware stories can arrive ahead of the packaged media cache."""
    url = row.get("url", "")
    match = re.fullmatch(r"https://www\.ithome\.com/(\d{1,3})/(\d{3})/(\d{3})\.htm", url)
    if not match or row["id"] != "it-" + "".join(match.groups()):
        return []
    try:
        with urllib.request.urlopen(url, timeout=4) as response:
            if response.geturl() != url:
                return []
            html = response.read(1024 * 1024).decode("utf-8", "ignore")
    except (OSError, HTTPException):
        return []
    links = re.findall(r"https://img\.ithome\.com/newsuploadfiles/[\w/-]+\.(?:jpg|jpeg|png|webp)", html)
    return list(dict.fromkeys(links))[:6]


def boards(root):
    folder = root / "data/boards"
    marks = {p.stem: "./assets/board-logos/" + p.name for p in sorted(LOCAL_LOGOS.iterdir())}
    media = root / "assets/board-media"
    media.mkdir(parents=True, exist_ok=True)

    def image(url):
        if not url:
            return ""
        digest = hashlib.sha256(url.encode()).hexdigest()
        if re.fullmatch(r"[a-f0-9]{64}\.webp", url):
            digest = url[:64]
        local = _local_media(digest)
        if not local and url.startswith("https://img.ithome.com/newsuploadfiles/"):
            try:
                local = _download(url, timeout=4)
            except (AssetError, HTTPException):
                pass
        if local:
            content, mime = local
            filename = digest + MEDIA_SUFFIX[mime]
            (media / filename).write_bytes(content)
            return "./assets/board-media/" + filename
        parts = urlsplit(url)
        if parts.scheme == "https" and parts.netloc in ALLOWED_IMAGE_HOSTS:
            return url
        return ""

    dashboard = read(folder / "dashboard.json")
    leader = dashboard["leaderboard"]
    for group in [leader, *leader.get("buckets", [])]:
        for model in group.get("models", []):
            creator = model.get("creator") or ""
            domain = CREATOR_DOMAINS.get(creator) or BENCHMARK_ORG_DOMAINS.get(creator.lower())
            if domain in marks:
                model["logoSrc"] = marks[domain]
    save(folder / "dashboard.json", dashboard)

    industry = read(folder / "industry.json")
    cache = read(PACKAGED_SNAPSHOTS / "industry-board-latest.json")
    avatars = {k.lower(): v for k, v in cache["hfAvatars"].items()}

    def decorate(row, org):
        mark = marks.get(BENCHMARK_ORG_DOMAINS.get(org.lower()))
        if mark:
            row["logoSrc"] = mark
        elif org.lower() in avatars:
            row["avatarSrc"] = image(avatars[org.lower()])

    for board in industry["benchmarks"]:
        for row in board["rows"]:
            decorate(row, row["modelId"].split("/")[0])
    for section in industry.get("hfNew", {}).get("periods", []):
        for period in section["periods"]:
            for row in period["items"]:
                decorate(row, row.get("owner") or row["repo"].split("/")[0])
    for period in industry.get("github", {}).get("periods", []):
        for row in period["rows"]:
            owner = row["name"].split("/")[0]
            if re.fullmatch(r"[A-Za-z0-9-]+", owner):
                row["avatarSrc"] = image(f"https://github.com/{owner}.png?size=64")
    logos = _funding_logos()
    funding = {
        r["url"]: logos.get(r.get("profileUrl")) or r.get("logoUrl")
        for r in cache["funding"]["items"]
        if r.get("url")
    }
    for row in industry.get("funding", {}).get("items", []):
        if url := funding.get(row.get("url")):
            row["logoSrc"] = image(url)
    save(folder / "industry.json", industry)

    details = read(PACKAGED_SNAPSHOTS / "product-details.json")
    market = read(PACKAGED_SNAPSHOTS / "hardware-market.json")
    for kind in ("products", "hardware"):
        path = folder / (kind + ".json")
        payload = read(path)
        items = read(PACKAGED_SNAPSHOTS / f"ai-{kind}-latest.json")["products"]
        if kind == "hardware":
            items.extend(item for group in market.values() for item in group["items"])
        lookup = {item["id"]: item for item in items}
        for row in payload["products"]:
            item = lookup.get(row["id"], {})
            url = item.get("image") or (item.get("productHunt") or {}).get("logo")
            gallery = item.get("gallery", [])
            if kind == "products":
                url = url or _product_marks().get(row["url"].rstrip("/"))
                gallery = details.get(row["id"], {}).get("images", [])
            elif not url and (pictures := news_images(row)):
                url, gallery = pictures[0], pictures
            if gallery:
                row["gallery"] = list(filter(None, map(image, gallery)))
            if url:
                row["imageSrc"] = (
                    row["gallery"][0] if gallery and gallery[0] == url and row["gallery"] else image(url)
                )
        save(path, payload)


if __name__ == "__main__":
    target = Path(sys.argv[1])
    sources(target)
    boards(target)
