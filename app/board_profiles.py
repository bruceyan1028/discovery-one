"""Bilingual board copy, matched by canonical profile, repository or release."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from functools import lru_cache
from pathlib import Path
from typing import Any

from . import gtranslate

Row = dict[str, Any]
_CJK = re.compile(r"[\u3400-\u9fff]")
_FUNDING = re.compile(r"https://(?:www\.)?recentfunding\.com/companies/([^/?#]+)/*(?:[?#].*)?")
_TYPES = {"models": ("模型", "model"), "spaces": ("应用", "Space"), "datasets": ("数据集", "dataset")}


@lru_cache(maxsize=3)
def _catalog(name: str) -> dict[str, Row]:
    path = Path(__file__).with_name("board_snapshots") / (name + ".json")
    return json.loads(path.read_text(encoding="utf-8"))


def product_detail(row: Row) -> Row:
    item = _catalog("product-details").get(str(row.get("id")))
    if item and row.get("name") == item["name"] and str(row.get("url")).rstrip("/") == item["url"].rstrip("/"):
        return item
    return {}


def _profile(kind: str, row: Row) -> Row | None:
    if kind == "funding":
        match = _FUNDING.fullmatch(str(row.get("profileUrl", "")))
        return _catalog("funding-profiles").get(match[1]) if match else None
    repo = row.get("name") if kind == "github" else row.get("repo") or row.get("modelId")
    return _catalog("project-profiles").get(f"{kind}/{repo}")


def _text(value: Any) -> str:
    return " ".join(value.split())[:360] if isinstance(value, str) else ""


def _languages(row: Row) -> tuple[str, str]:
    en, zh = _text(row.get("description")), _text(row.get("descriptionCn"))
    if _CJK.search(en) and not _CJK.search(zh):
        en, zh = zh, en
    return (en if re.search("[a-zA-Z]", en) and not _CJK.search(en) else "",
            zh if _CJK.search(zh) else "")


def _projects(group: str, data: Row) -> Iterable[tuple[str, str, Row]]:
    if group == "github":
        for period in data.get("periods") or []:
            for row in period.get("rows") or []:
                if row.get("name"):
                    yield "github", row["name"], row
        return
    for section in data.get("sections" if group == "hfTrending" else "periods") or []:
        kind = section.get("key")
        if kind not in _TYPES:
            continue
        periods = [section] if group == "hfTrending" else section.get("periods") or []
        for period in periods:
            for row in period.get("items") or []:
                if repo := row.get("repo") or row.get("modelId"):
                    yield kind, repo, row


def retain_translations(group: str, previous: Row, current: Row) -> None:
    """Carry a translation across ranking windows only when the original text still matches."""
    known = {}
    for kind, repo, row in _projects(group, previous):
        en, zh = _languages(row)
        if en and zh:
            known[kind, repo, en] = known[kind, repo, zh] = (en, zh)
    for kind, repo, row in _projects(group, current):
        en, zh = _languages(row)
        if bool(en) != bool(zh) and (pair := known.get((kind, repo, en or zh))):
            row.update(description=pair[0], descriptionCn=pair[1])


def translate_public(kind: str, rows: Iterable[Row]) -> None:
    """Only freshly fetched public summaries go to translation, never viewer requests."""
    pending: dict[str, dict[str, list[Row]]] = {"zh-CN": {}, "en": {}}
    for row in rows:
        if _profile(kind, row):
            continue
        en, zh = _languages(row)
        if bool(en) == bool(zh):
            continue
        language = "zh-CN" if en else "en"
        pending[language].setdefault(en or zh, []).append(row)
    for target, group in pending.items():
        if not group:
            continue
        texts = list(group)[:50]
        translated = gtranslate.translate_texts(texts, target=target, preserve_terms=True)
        for source, output in zip(texts, translated, strict=False):
            if output and bool(_CJK.search(output)) == (target == "zh-CN"):
                en, zh = (source, output) if target == "zh-CN" else (output, source)
                for row in group[source]:
                    row.update(description=en, descriptionCn=zh)


def describe(kind: str, row: Row) -> None:
    """Always usable offline. For unseen resources use only disclosed metadata."""
    if profile := _profile(kind, row):
        row.update(profile)
        return
    en, zh = _languages(row)
    if en and zh:
        return
    if kind == "funding":
        name = _text(row.get("company"))
        amount = _text(row.get("amountDisplay"))
        sector = "AI agents" if row.get("industry") == "AI 智能体" else "AI"
        label = "AI 智能体" if sector == "AI agents" else sector
        funding = f" of {amount}" if amount and not _CJK.search(amount) else ""
        cn_amount = f"，披露金额为 {amount}" if funding else ""
        en = en or f"{name} announced funding{funding} in the {sector} sector."
        zh = zh or f"{name} 在 {label} 领域公布了一轮融资{cn_amount}。"
    elif kind == "github":
        language = _text(row.get("language"))
        owner = _text(row.get("name")).split("/")[0]
        en = en or f"A GitHub repository maintained by {owner}" + (f", written in {language}." if language else ".")
        zh = zh or f"由 {owner} 维护的 GitHub 项目" + (f"，主要使用 {language} 开发。" if language else "。")
    else:
        owner = _text(row.get("owner") or row.get("repo")).split("/")[0]
        cn_type, en_type = _TYPES.get(kind, ("资源", "resource"))
        task = _text(row.get("task")).replace("-", " ")
        en = en or f"A Hugging Face {en_type} from {owner}" + (f" for {task}." if task else ".")
        zh = zh or f"{owner} 在 Hugging Face 发布的{cn_type}" + (f"，任务类型为 {task}。" if task else "。")
    row.update(description=en, descriptionCn=zh)
