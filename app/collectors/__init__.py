"""Collector registry.

Every source type returns a list of :class:`RawItem`. Collectors never write to
the database; normalization, dedupe and persistence live in ``app.pipeline``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..config import Settings
from ..robots import is_allowed_url


@dataclass
class RawItem:
    title: str
    url: str = ""
    summary: str = ""
    published: Any = None
    content_type: str = "article"
    guid: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


class CollectorError(RuntimeError):
    pass


def collect(source: dict[str, Any], settings: Settings) -> list[RawItem]:
    source_type = (source.get("type") or "").lower()
    url = str(source.get("url") or "")
    page_types = {"rss", "jsonapi", "html_list", "sitemap", "jina", "browser"}
    if url and source_type in page_types and not is_allowed_url(url, settings):
        raise CollectorError(
            "robots_disallow: robots.txt does not allow this path for our user agent; "
            "the source is unsupported"
        )
    if source_type == "rss":
        from .rss import collect_rss

        return collect_rss(source, settings)
    if source_type == "jsonapi":
        from .jsonapi import collect_jsonapi

        return collect_jsonapi(source, settings)
    if source_type == "html_list":
        from .html_list import collect_html_list

        return collect_html_list(source, settings)
    if source_type == "sitemap":
        from .sitemap import collect_sitemap

        return collect_sitemap(source, settings)
    if source_type == "jina":
        from .jina import collect_jina

        return collect_jina(source, settings)
    if source_type == "hackernews":
        from .hackernews import collect_hackernews

        return collect_hackernews(source, settings)
    if source_type == "x_api":
        from .x_api import collect_x_api

        return collect_x_api(source, settings)
    if source_type == "youtube_api":
        from .youtube_api import collect_youtube_api

        return collect_youtube_api(source, settings)
    if source_type == "browser":
        from .browser import collect_browser

        return collect_browser(source, settings)
    raise CollectorError(f"unsupported source type: {source_type or '(none)'}")


def clean_items(items: list[RawItem], max_items: int) -> list[RawItem]:
    cleaned: list[RawItem] = []
    seen: set[str] = set()
    for item in items:
        title = (item.title or "").strip()
        url = (item.url or "").strip()
        if not title:
            continue
        if url and not (url.startswith("http://") or url.startswith("https://")):
            url = ""
        if url and url in seen:
            continue  # the same card often links its title, image and a "Read more"
        if url:
            seen.add(url)
        cleaned.append(
            RawItem(
                title=title,
                url=url,
                summary=(item.summary or "").strip(),
                published=item.published,
                content_type=item.content_type or "article",
                guid=str(item.guid or ""),
                extra=item.extra,
            )
        )
        if len(cleaned) >= max_items:
            break
    return cleaned
