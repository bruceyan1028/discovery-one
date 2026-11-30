"""Local source administration: apply seed files and import OPML.

This is the bridge between the browser workbench export and the database. It
never fetches source content; validation is structural (id / type / URL) so an
offline export can be applied safely.
"""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .db import Database
from .onboarding.agent import ALLOWED_TYPES
from .util import now_ms

ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,119}$")
TIERS = {"official", "media", "research", "industry", "government", "policy", "community", "code"}


class SourceAdminError(RuntimeError):
    pass


def _url_ok(url: str) -> bool:
    try:
        parsed = urlsplit(url)
    except ValueError:
        return False
    return parsed.scheme in {"http", "https"} and bool(parsed.hostname) and not parsed.username


def _slug(value: str, fallback: str = "source") -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (value or "").lower()).strip("-")
    return (slug or fallback)[:100]


def load_rows(path: str | Path) -> list[dict[str, Any]]:
    target = Path(path).expanduser()
    if not target.is_file():
        raise SourceAdminError(f"文件不存在：{target}")
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SourceAdminError(f"无法读取 JSON：{exc}") from exc
    rows = payload.get("sources") if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        raise SourceAdminError("种子文件必须是数组，或包含 sources 数组")
    return [row for row in rows if isinstance(row, dict)]


def normalize_row(raw: dict[str, Any], index: int) -> dict[str, Any]:
    source_id = str(raw.get("source_id") or raw.get("id") or "").strip()
    name = str(raw.get("name") or "").strip()
    source_type = str(raw.get("type") or "").strip().lower()
    url = str(raw.get("url") or raw.get("endpoint") or "").strip()
    tier = str(raw.get("tier") or "community").strip().lower()
    config = raw.get("config") or raw.get("extra_config") or {}
    if isinstance(config, str):
        try:
            config = json.loads(config)
        except ValueError as exc:
            raise SourceAdminError(f"第 {index + 1} 条 config 不是 JSON") from exc
    if not isinstance(config, dict):
        raise SourceAdminError(f"第 {index + 1} 条 config 必须是对象")
    errors = []
    if not source_id or not ID_RE.match(source_id):
        errors.append("source_id 非法（小写字母/数字/._-，≤120）")
    if not name:
        errors.append("缺少 name")
    if source_type not in ALLOWED_TYPES:
        errors.append(f"未知类型 {source_type or '(空)'}")
    if not _url_ok(url):
        errors.append("URL 必须是 http/https 且不含账号密码")
    if tier not in TIERS:
        tier = "community"
    if errors:
        raise SourceAdminError(f"第 {index + 1} 条（{source_id or '?'}）：" + "；".join(errors))
    raw_enabled = raw.get("enabled", True)
    enabled = not (raw_enabled is False or raw_enabled == 0 or raw_enabled == "0")
    return {
        "source_id": source_id,
        "name": name[:200],
        "type": source_type,
        "url": url[:1000],
        "tier": tier,
        "enabled": enabled,
        "license": str(raw.get("license") or "terms-review-required")[:120],
        "notes": str(raw.get("notes") or ""),
        "config": config,
    }


def plan_apply(db: Database, rows: list[dict[str, Any]], *, prune: bool = False, keep_enabled: bool = False) -> dict[str, Any]:
    normalized: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, raw in enumerate(rows):
        row = normalize_row(raw, index)
        if row["source_id"] in seen:
            raise SourceAdminError(f"source_id 重复：{row['source_id']}")
        seen.add(row["source_id"])
        normalized.append(row)

    existing_rows = db.query("SELECT * FROM sources ORDER BY source_id")
    existing = {row["source_id"]: row for row in existing_rows}
    added, updated, unchanged = [], [], []
    for row in normalized:
        current = existing.get(row["source_id"])
        if not current:
            added.append(row["source_id"])
            continue
        if keep_enabled:
            row["enabled"] = bool(current["enabled"])
        target = row
        current_config = current.get("config") or ""
        try:
            current_config_obj = json.loads(current_config) if current_config else {}
        except ValueError:
            current_config_obj = {}
        same = (
            current.get("name") == target["name"]
            and current.get("type") == target["type"]
            and current.get("url") == target["url"]
            and current.get("tier") == target["tier"]
            and (current.get("license") or "") == target["license"]
            and (current.get("notes") or "") == target["notes"]
            and bool(current.get("enabled")) == target["enabled"]
            and current_config_obj == target["config"]
        )
        (unchanged if same else updated).append(row["source_id"])

    missing = sorted(set(existing) - seen) if prune else []
    return {
        "rows": normalized,
        "added": added,
        "updated": updated,
        "unchanged": unchanged,
        "disabled_missing": missing,
        "total": len(normalized),
        "keep_enabled": keep_enabled,
        "prune": prune,
    }


def apply_sources(
    db: Database,
    rows: list[dict[str, Any]],
    *,
    dry_run: bool = True,
    prune: bool = False,
    keep_enabled: bool = False,
) -> dict[str, Any]:
    plan = plan_apply(db, rows, prune=prune, keep_enabled=keep_enabled)
    report = {
        "ok": True,
        "dry_run": dry_run,
        "total": plan["total"],
        "added": len(plan["added"]),
        "updated": len(plan["updated"]),
        "unchanged": len(plan["unchanged"]),
        "disabled_missing": len(plan["disabled_missing"]),
        "added_ids": plan["added"][:30],
        "updated_ids": plan["updated"][:30],
        "disabled_ids": plan["disabled_missing"][:30],
        "keep_enabled": keep_enabled,
        "prune": prune,
    }
    if dry_run:
        return report

    now = now_ms()
    for row in plan["rows"]:
        values = {
            "name": row["name"],
            "type": row["type"],
            "url": row["url"],
            "tier": row["tier"],
            "enabled": 1 if row["enabled"] else 0,
            "license": row["license"],
            "notes": row["notes"],
            "config": json.dumps(row["config"], ensure_ascii=False),
            "updated_at": now,
        }
        if row["source_id"] in set(plan["added"]):
            db.insert(
                "sources",
                {
                    "source_id": row["source_id"],
                    **values,
                    "last_fetched_at": 0,
                    "last_status": "",
                    "last_error": "",
                    "created_at": now,
                },
            )
        else:
            db.update("sources", {"source_id": row["source_id"]}, values)
    for source_id in plan["disabled_missing"]:
        db.update(
            "sources",
            {"source_id": source_id},
            {"enabled": 0, "updated_at": now},
        )
    report["ok"] = True
    return report


def _opml_name(node: ET.Element) -> str:
    return (
        node.get("title")
        or node.get("text")
        or (urlsplit(node.get("xmlUrl") or "").hostname or "")
    ).strip()


def parse_opml(path: str | Path) -> list[dict[str, Any]]:
    target = Path(path).expanduser()
    if not target.is_file():
        raise SourceAdminError(f"OPML 不存在：{target}")
    try:
        root = ET.parse(target).getroot()
    except (OSError, ET.ParseError) as exc:
        raise SourceAdminError(f"OPML 解析失败：{exc}") from exc

    rows: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    seen_ids: set[str] = set()
    for node in root.iter("outline"):
        xml_url = (node.get("xmlUrl") or node.get("xmlurl") or "").strip()
        if not xml_url or xml_url in seen_urls:
            continue
        if not _url_ok(xml_url):
            continue
        seen_urls.add(xml_url)
        host = urlsplit(xml_url).hostname or "feed"
        base = _slug(host) + "-rss"
        source_id = base
        suffix = 2
        while source_id in seen_ids:
            source_id = f"{base}-{suffix}"
            suffix += 1
        seen_ids.add(source_id)
        config = {"content_type": "article", "max_items": 30}
        website = (node.get("htmlUrl") or node.get("htmlurl") or "").strip()
        if _url_ok(website):
            config["website"] = website
        rows.append(
            {
                "source_id": source_id,
                "name": _opml_name(node)[:200] or host,
                "type": "rss",
                "url": xml_url[:1000],
                "tier": "community",
                "enabled": True,
                "license": "terms-review-required",
                "notes": "Imported from OPML; verify the publisher's terms and robots.txt.",
                "config": config,
            }
        )
    return rows


def import_opml(path: str | Path, out: str | Path) -> dict[str, Any]:
    rows = parse_opml(path)
    target = Path(out).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"ok": True, "imported": len(rows), "out": str(target)}


def health_report(db: Database, *, fail_only: bool = False) -> dict[str, Any]:
    rows = db.query(
        "SELECT source_id, name, type, enabled, last_status, last_error, last_fetched_at "
        "FROM sources ORDER BY last_status, source_id"
    )
    enabled = [row for row in rows if row["enabled"]]
    failed = [row for row in rows if row["last_status"] and row["last_status"] != "ok"]
    never = [row for row in rows if not row["last_status"]]
    items = failed if fail_only else rows
    return {
        "total": len(rows),
        "enabled": len(enabled),
        "disabled": len(rows) - len(enabled),
        "failed": len(failed),
        "never_fetched": len(never),
        "items": items,
    }
