"""Public WeChat RSS adapters. No session, login or account credentials."""
from __future__ import annotations

import re
from html import unescape
from urllib.parse import parse_qs, urlencode, urlsplit

from bs4 import BeautifulSoup

_PROVIDER = "wechat2rss.bestblogs.dev"
_MP = "mp.weixin.qq.com"


def is_feed(url: str) -> bool:
    return bool(re.fullmatch(r"https://wechat2rss\.bestblogs\.dev/feed/[0-9a-f]{40}\.xml", url, re.I))


def _proxy_target(url: str, route: str) -> str:
    parts = urlsplit(unescape(url))
    if parts.scheme == "https" and parts.netloc.lower() == _PROVIDER and parts.path.rstrip("/") == route:
        return parse_qs(parts.query).get("u", [""])[0]
    return url


def article_url(raw: str) -> str:
    """Only unwrap a known redirect to a real article. Both __biz and slugs are case sensitive."""
    try:
        parts = urlsplit(_proxy_target(raw.strip(), "/link-proxy"))
        if parts.scheme not in ("http", "https") or parts.netloc.lower() != _MP:
            return ""
        path = parts.path.rstrip("/")
        if re.fullmatch(r"/s/[\w-]+", path, re.ASCII):
            return f"https://{_MP}{path}"
        if path != "/s":
            return ""
        query = parse_qs(parts.query.replace("&amp;", "&"), max_num_fields=100)
    except ValueError:
        return ""
    keys = ("__biz", "mid", "idx", "sn")
    if not all(len(query.get(key, [])) == 1 for key in keys[:3]):
        return ""
    if not all(query[key][0].isdigit() for key in ("mid", "idx")):
        return ""
    stable = urlencode([(key, query[key][0]) for key in keys if key in query], safe="=")
    return f"https://{_MP}/s?{stable}"


def clean_feed_body(body: str) -> str:
    """Keep the publisher's text and images, without the RSS bridge's jump button."""
    soup = BeautifulSoup(body, "html.parser")
    for tag in soup.find_all("a", href=True):
        link = article_url(tag["href"])
        if link and tag.get_text(strip=True) == "跳转微信打开":
            tag.decompose()
        elif link:
            tag["href"] = link
    for img in soup.find_all("img"):
        src = img.get("data-src") or img.get("src") or ""
        try:
            target = _proxy_target(src, "/img-proxy")
            parts = urlsplit(target)
        except ValueError:
            continue
        if parts.scheme == "https" and parts.netloc.lower() in {"mmbiz.qpic.cn", "mmbiz.qlogo.cn"}:
            img["src"] = target
            img.attrs.pop("data-src", None)
    return str(soup)
