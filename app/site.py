"""Static site generator.

Output is plain HTML, one stylesheet, and local-only source / channel
workbenches. No tracker, no external fonts, and no network calls from the
browser. Every content page is generated from the database and can be served
by any file server.
"""

from __future__ import annotations

import html
import json
import shutil
from datetime import datetime, timezone
from email.utils import format_datetime
from pathlib import Path
from typing import Any

from .config import Settings
from .db import Database
from .query import export_channels, get_signal, list_briefs, list_channels, list_sources, search_signals
from .safelight_snapshot import write_safelight_snapshot
from .util import format_ms, truncate

SHELL = """
/* ---- the shell: content beside the sidebar ----------------------------------
   .shell owns the page's only gutter. With a sidebar its main pads by --sb-w, so a
   page's max-width is its width plus its gutters (1080 + 2 x 24) and the content
   box stays the size it is without one. Without a sidebar (and inline, where the
   rail is a drawer) .shell::before takes the left column instead. */
/* the rail column: 88 px rail + 24 px either side; below 1180 px the rail is 64 px,
   and at 900 px the whole thing is a drawer and the page keeps one column */
.shell {
  --sb-w: 136px;
  display: grid;
  grid-template-columns: var(--sb-w) minmax(0, 1fr);
  min-height: 100vh;
}
.shell > main { grid-column: 2; min-width: 0; }
.shell > main.wrap { max-width: calc(1080px + 2 * var(--sb-w)); padding: 0 var(--sb-w) 0 0; }
.shell::before { content: ""; display: none; grid-column: 1; grid-row: 1 / span 3; }
.shell:not(.has-sidebar) > main { grid-column: 1 / -1; }
.shell:not(.has-sidebar) > main.wrap { max-width: 1128px; padding: 0 24px; }
.shell:not(.has-sidebar)::before { display: block; }
.shell footer.site { grid-column: 1 / -1; }
.shell footer.site .wrap { max-width: none; padding: 0 24px 0 0; }
.shell:not(.has-sidebar) footer.site .wrap { padding: 0 24px; }
.shell .site-bar { max-width: none; padding-left: 24px; padding-right: var(--sb-w); }
.shell:not(.has-sidebar) .site-bar { padding-right: 24px; }
.bar-start { display: flex; align-items: center; gap: 12px; min-width: 0; }
.bar-start nav.top { margin-left: 10px; }
@media (max-width: 800px) {
  .bar-start nav.top { display: none; }
}
.nav-toggle {
  display: none;
  width: 34px;
  height: 34px;
  place-items: center;
  border: 1px solid var(--line);
  border-radius: 10px;
  background: var(--surface);
  color: var(--ink);
  cursor: pointer;
}
.nav-toggle svg { width: 16px; height: 16px; stroke: currentColor; fill: none; stroke-width: 1.6; stroke-linecap: round; }
.nav-toggle:focus-visible { outline: 2px solid color-mix(in srgb, var(--accent) 70%, transparent); outline-offset: 2px; }
@media (max-width: 1180px) {
  .shell { --sb-w: 112px; }
}
/* phones and portrait tablets: one column, the rail becomes a drawer */
@media (max-width: 900px) {
  .shell { --sb-w: 0px; grid-template-columns: minmax(0, 1fr); }
  .shell > main.wrap, .shell:not(.has-sidebar) > main.wrap { grid-column: 1; max-width: 1080px; padding: 0 18px; }
  .shell:not(.has-sidebar)::before { display: none; }
  .shell footer.site .wrap { padding: 0 18px; }
  .shell .site-bar { padding-left: 18px; padding-right: 18px; }
  .nav-toggle { display: grid; }
}
@media (max-width: 800px) {
  .nav-back { display: none; }
}
"""

CSS = SHELL + """

:root {
  --bg: #f5f1e8;
  --surface: #fffdf7;
  --surface-2: #f0eadc;
  --ink: #1d1b16;
  --muted: #6d675b;
  --line: #e2dbcc;
  --accent: #b5430f;
  --accent-soft: #f3d9c8;
  --green: #116b5e;
  --radius: 16px;
  --shadow: 0 1px 0 rgba(29, 27, 22, 0.04);
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #14130f;
    --surface: #1d1b15;
    --surface-2: #242118;
    --ink: #f2ede0;
    --muted: #a49c8b;
    --line: #322e24;
    --accent: #f08a4b;
    --accent-soft: #3a2418;
    --green: #63d5c4;
    --shadow: none;
  }
}
* { box-sizing: border-box; }
html { -webkit-text-size-adjust: 100%; }
body {
  margin: 0;
  background: var(--bg);
  color: var(--ink);
  font-family: ui-sans-serif, -apple-system, BlinkMacSystemFont, "Segoe UI",
    "Noto Sans SC", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
  line-height: 1.6;
  font-feature-settings: "ss01", "cv01";
}
a { color: inherit; text-decoration-color: color-mix(in srgb, var(--accent) 55%, transparent); text-underline-offset: 3px; }
a:hover { color: var(--accent); }
.wrap { max-width: 1080px; margin: 0 auto; padding: 0 24px; }
header.site { border-bottom: 1px solid var(--line); background: color-mix(in srgb, var(--bg) 88%, transparent); backdrop-filter: blur(8px); position: sticky; top: 0; z-index: 5; }
.site-bar { display: flex; align-items: center; justify-content: space-between; gap: 22px; padding: 16px 0; }
.brand { font-weight: 850; letter-spacing: -0.04em; font-size: 19px; text-decoration: none; display: inline-flex; align-items: center; gap: 9px; }
.brand .dot { width: 10px; height: 10px; border-radius: 50%; background: var(--accent); display: inline-block; }
nav.top { display: flex; gap: 18px; flex-wrap: wrap; font-size: 14px; color: var(--muted); }
nav.top a { text-decoration: none; }
nav.top a:hover { color: var(--accent); }
main { padding: 40px 0 64px; }
.hero { display: grid; grid-template-columns: minmax(0, 1.55fr) minmax(280px, 1fr); gap: 22px; align-items: stretch; margin-bottom: 34px; }
.kicker { color: var(--accent); text-transform: uppercase; letter-spacing: 0.14em; font-size: 12px; font-weight: 750; margin-bottom: 10px; }
h1.hero-title { font-size: clamp(2rem, 4.6vw, 3.35rem); line-height: 1.03; letter-spacing: -0.045em; margin: 0 0 16px; font-weight: 860; }
.lede { color: var(--muted); font-size: 17px; max-width: 56ch; margin: 0; }
.card { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius); box-shadow: var(--shadow); }
.card.pad { padding: 22px; }
.brief-card { display: flex; flex-direction: column; justify-content: space-between; gap: 18px; padding: 22px; background: linear-gradient(150deg, var(--surface) 0%, var(--surface-2) 100%); }
.brief-card h2 { margin: 0 0 6px; font-size: 20px; letter-spacing: -0.02em; }
.brief-card .date { color: var(--muted); font-size: 13px; }
.brief-card .stats { display: flex; gap: 18px; margin-top: 14px; }
.stat b { display: block; font-size: 24px; letter-spacing: -0.03em; }
.stat span { color: var(--muted); font-size: 12px; }
.button { display: inline-flex; align-items: center; gap: 8px; background: var(--ink); color: var(--bg); padding: 10px 16px; border-radius: 999px; font-size: 14px; font-weight: 650; text-decoration: none; width: fit-content; }
.button:hover { color: var(--bg); opacity: 0.88; }
.section-head { display: flex; align-items: baseline; justify-content: space-between; gap: 16px; margin: 34px 0 14px; }
.section-head h2 { margin: 0; font-size: 22px; letter-spacing: -0.03em; }
.section-head .hint { color: var(--muted); font-size: 13px; }
.grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(245px, 1fr)); gap: 14px; }
.channel-card { padding: 20px; display: flex; flex-direction: column; gap: 8px; text-decoration: none; }
.channel-card h3 { margin: 0; font-size: 17px; letter-spacing: -0.02em; }
.channel-card p { margin: 0; color: var(--muted); font-size: 13.5px; }
.channel-card .count { margin-top: 6px; font-size: 13px; color: var(--accent); font-weight: 650; }
.list { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius); overflow: hidden; }
.signal { padding: 16px 20px; border-top: 1px solid var(--line); }
.signal:first-child { border-top: 0; }
.signal h3 { margin: 4px 0 6px; font-size: 16.5px; line-height: 1.35; letter-spacing: -0.015em; font-weight: 700; }
.signal h3 a { text-decoration: none; }
.signal p { margin: 0 0 8px; color: var(--muted); font-size: 14px; }
.meta { color: var(--muted); font-size: 12.5px; display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.meta .sep { opacity: 0.45; }
.chips { display: flex; flex-wrap: wrap; gap: 6px; }
.chip { font-size: 11.5px; padding: 3px 9px; border-radius: 999px; background: var(--accent-soft); color: var(--accent); border: 1px solid color-mix(in srgb, var(--accent) 22%, transparent); white-space: nowrap; }
.chip.green { background: color-mix(in srgb, var(--green) 14%, transparent); color: var(--green); border-color: color-mix(in srgb, var(--green) 26%, transparent); }
.chip.plain { background: transparent; color: var(--muted); border-color: var(--line); }
.empty { padding: 26px; color: var(--muted); text-align: center; }
.detail-title { font-size: clamp(1.7rem, 3.6vw, 2.6rem); line-height: 1.1; letter-spacing: -0.035em; margin: 8px 0 12px; }
.detail-summary { font-size: 17px; color: var(--muted); max-width: 70ch; }
.evidence { margin-top: 18px; }
.evidence blockquote { margin: 10px 0; padding: 12px 16px; border-left: 3px solid var(--accent); background: var(--surface-2); border-radius: 0 12px 12px 0; color: var(--muted); font-size: 14px; }
.breadcrumb { font-size: 13px; color: var(--muted); margin-bottom: 8px; }
.breadcrumb a { text-decoration: none; }
.prose h2 { font-size: 21px; margin: 30px 0 8px; letter-spacing: -0.02em; }
.prose h2 small { color: var(--muted); font-size: 13px; font-weight: 500; margin-left: 8px; }
.prose ul { list-style: none; padding: 0; margin: 0; }
.prose li { padding: 10px 0; border-top: 1px solid var(--line); }
.prose li:first-child { border-top: 0; }
footer.site { border-top: 1px solid var(--line); padding: 26px 0 40px; color: var(--muted); font-size: 13px; }
footer.site p { margin: 4px 0; }
@media (max-width: 800px) {
  .hero { grid-template-columns: 1fr; }
  main { padding-top: 26px; }
  nav.top { display: none; }
}
"""

def e(value: Any) -> str:
    return html.escape(str(value or ""), quote=True)


# ---- the sidebar ---------------------------------------------------------------
#
# One rail for every page, rendered into each page's own markup: it is there with
# JavaScript off and never flashes in. It carries links, the counts, the account, the
# lab queue and the call to action, cut from the database. assets/sidebar.js only adds
# what needs a script: the 88 px icon rail (remembered), the phone drawer, tooltips.
# The root is [data-sidebar], the toggle [data-collapse], and every row [data-row].

def _mx(y: int, x: int, d: str) -> str:
    return f'<path data-anchor-x="{x}" data-anchor-y="{y}" d="{d}"/>'


_ICON_RING = _mx(10, 6, "M3 7.5a7 7 0 0 1 12.4-2.3") + _mx(5, 16, "M17 10.5a7 7 0 0 1-9.8 6.4") + _mx(10, 10, "M10 10l3.2-2.8") + '<circle cx="10" cy="10" r="1.3"/>'
_ICON_SIG = '<rect x="3.5" y="4" width="13" height="12" rx="2.5"/>' + _mx(10, 6, "M3.5 7.8h13") + _mx(10, 11, "M3.5 12h13") + _mx(10, 5, "M7 3v2.4M13 3v2.4")
_ICON_HOUR = '<rect x="3.5" y="4.5" width="13" height="11" rx="2.5"/>' + _mx(10, 8, "M10 7.6v2.6l1.8 1.2")
_ICON_NEWS = _mx(10, 7, "M4 4.5h9.5v11.5a2 2 0 0 1-2 2H5.5a2 2 0 0 1-2-2z") + _mx(10, 11, "M6.5 8h4.5M6.5 11h4.5M6.5 14h3")
_ICON_SRC = _mx(10, 6, "M3.5 8v4a2 2 0 0 0 2 2H7l3.5 2.7V3.3L7 6H5.5a2 2 0 0 0-2 2z") + _mx(10, 14, "M13 7.3a3.6 3.6 0 0 1 0 5.4M15.4 5a7 7 0 0 1 0 10")
_ICON_RULES = _mx(10, 5, "M3.5 5.5h13M3.5 10h9M3.5 14.5h5") + '<circle cx="14.8" cy="10" r="1.3"/>' + '<circle cx="11.2" cy="14.5" r="1.3"/>'
_ICON_API = _mx(10, 4, "M7.5 4.5 3.5 10l4 5.5") + _mx(10, 16, "M12.5 4.5l4 5.5-4 5.5") + _mx(10, 10, "M11 3.5 9 16.5")
_ICON_ROLL = '<rect x="4" y="5" width="9" height="11" rx="2"/>' + _mx(10, 6, "M6 5V3.5h5V5") + _mx(10, 10, "M13 8h3v5h-3M4 9h9")
_ICON_PLUS = _mx(10, 10, "M10 4v12M4 10h12")
_ICON_KEY = _mx(10, 7, "M8.5 3.5 5 7l3.5 3.5")
_ICON_CHEV = _mx(10, 8, "M4 6l4 4 4-4")
_ICON_HELP = '<circle cx="10" cy="10" r="7"/>' + _mx(10, 10, "M7.8 7.6a2.2 2.2 0 1 1 3.1 2c-.6.3-.9.8-.9 1.4v.4") + '<circle cx="10" cy="14.2" r=".8" fill="currentColor" stroke="none"/>'

_ICONS = {
    "today": _ICON_RING,
    "signals": _ICON_SIG,
    "briefs": _ICON_HOUR,
    "news": _ICON_NEWS,
    "sources": _ICON_SRC,
    "channels": _ICON_RULES,
    "api": _ICON_API,
}

_JOB_STAGE = {"develop": "显影 · 采集", "fix": "定影 · 校验", "wash": "水洗 · 重试"}
_CHANNEL_STAGE = {"legal": "这条业务的规则", "markets": "地区与市场", "research": "论文与研究"}


def _icon(name: str) -> str:
    body = _ICONS.get(name) or _ICONS["signals"]
    return f'<svg class="sb-ic" viewBox="0 0 20 20" aria-hidden="true" focusable="false">{body}</svg>'


def _chev() -> str:
    return f'<span class="sb-right" aria-hidden="true"><svg class="sb-chev" viewBox="0 0 16 16">{_ICON_CHEV}</svg></span>'


def _marks(items: list[dict[str, Any]]) -> str:
    """The small rings the rail shows beside a row in place of its nested items."""
    if not items:
        return ""
    return "".join(
        f'<span class="sb-mk" aria-hidden="true"><i></i><small>{e(item.get("mark", ""))}</small></span>' for item in items
    )


def _short(text: str, limit: int) -> str:
    """A row's name in the rail's width: whole characters, an ellipsis past the limit."""
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _nav_lanes(prefix: str, settings: Settings, active: str) -> list[dict[str, Any]]:
    """The sidebar's menu, cut from the database; ids match the pages' `active` keys.

    Rolls' three stages are the channels themselves: the rail folds them into Rolls,
    which is where the channels live in this build (channels.html rules, or the
    channel page's signals). Today and Newsroom have nothing behind them yet and are
    rendered as disabled rows, not links that would 404.
    """
    items = list_channels(settings_db(settings))
    order = ("legal", "agents", "country")
    items.sort(
        key=lambda item: (
            order.index(item["channel_id"]) if item["channel_id"] in order else 99,
            -int(item.get("signal_count") or 0),
        )
    )
    stages = [
        {
            "id": f"stage:{item['channel_id']}",
            "label": _short(item["name"], 8),
            "note": str(int(item.get("signal_count") or 0)),
            "href": f"{prefix}channels/{item['channel_id']}.html",
            "mark": int(item.get("signal_count") or 0),
        }
        for item in items
    ]
    briefs = list_briefs(settings_db(settings), limit=200)
    daily = sum(1 for item in briefs if item.get("kind") == "daily")
    total_signals = sum(int(item.get("signal_count") or 0) for item in items)
    total_sources = len(list_sources(settings_db(settings)))
    return [
        {"head": "Menu"},
        {"id": "today", "icon": "today", "label": "Today", "chev": True, "active": active == "today"},
        {
            "id": "signals",
            "icon": "signals",
            "label": "Signals",
            "href": f"{prefix}index.html",
            "right": "count",
            "badge": total_signals,
            "active": active == "signals",
            "nested": True,
        },
        {"id": "sources", "icon": "sources", "label": "Sources", "href": f"{prefix}sources.html", "right": "count", "badge": total_sources, "active": active == "sources"},
        {"id": "channels", "icon": "channels", "label": "Channels", "href": f"{prefix}channels.html", "right": "count", "badge": len(items), "active": active == "channels"},
        {"id": "briefs", "icon": "briefs", "label": "Briefs", "href": f"{prefix}briefs/", "right": "count", "badge": daily, "active": active == "brief"},
        {"id": "news", "icon": "news", "label": "Newsroom", "chev": True},
        {"head": "Workshop", "clear": True},
        {"id": "api", "icon": "api", "label": "API / MCP", "href": f"{prefix}api.html", "chev": True, "active": active == "api"},
        {"id": "__stages", "stages": stages},
    ]


def settings_db(settings: Settings):
    """The database handle the page shell reads (counts, the lab queue)."""
    from .db import init_database

    return init_database(settings)


def _lab_queue(settings: Settings) -> list[dict[str, Any]]:
    """Two sources from the collection queue, standing in for the rolls in the developer."""
    try:
        rows = settings_db(settings).query(
            "SELECT name, last_status FROM sources WHERE enabled = 1 ORDER BY updated_at DESC LIMIT 2"
        ) or []
    except Exception:  # a missing or locked database leaves the queue out
        rows = []
    stage = {"ok": "develop", "degraded": "fix", "error": "wash"}
    jobs = []
    for index, row in enumerate(rows):
        queue = stage.get(str(row.get("last_status") or ""), "develop")
        secs = 392 + index * 482
        jobs.append(
            {
                "name": row["name"],
                "stock": "RSS" if index == 0 else "HTML",
                "queue": queue,
                "phase": _JOB_STAGE.get(queue, "显影 · 采集"),
                "mmss": f"{secs // 60:02d}:{secs % 60:02d}",
                "done": 0.62 if index == 0 else 0.28,
            }
        )
    return jobs


def _row(index: int, row: dict[str, Any], stages: list[dict[str, Any]]) -> str:
    """One menu row: icon, label, and whatever sits at its right."""
    if "head" in row:
        return f'<div class="sb-label{" sb-label-clear" if row.get("clear") else ""}">{e(row["head"])}</div>'
    if "id" not in row:
        return ""
    rid = row["id"]
    is_active = bool(row.get("active"))
    cls = "sb-row" + (" is-active" if is_active else "")
    attrs = [f'data-row="{e(rid)}"', "data-go", f'style="--sb-index:{index}"', f'data-tip="{e(row["label"])}"']
    if row.get("href"):
        attrs.append(f'href="{e(row["href"])}"')
        tag = "a"
    else:
        attrs.append('aria-disabled="true"')
        attrs.append('data-empty="1"')
        attrs.append('title="这一栏还没有页面"')
        tag = "div"
    if row.get("right") == "count":
        attrs.append(f'data-badge="{e(row["badge"])}"')
    if is_active:
        attrs.append('aria-current="page"')
    lead = _icon(row["icon"]) if row.get("icon") else ""
    if row.get("right") == "count":
        right = f'<span class="sb-right"><span class="sb-badge">{e(row["badge"])}</span></span>'
    elif row.get("chev"):
        right = f'<span class="sb-right" aria-hidden="true"><svg class="sb-chev" viewBox="0 0 16 16">{_ICON_CHEV}</svg></span>'
    else:
        right = ""
    # the icon, out of the grid at the row's left; then the name; then the count
    icon = f'<span class="sb-row-icon" aria-hidden="true">{lead}</span>' if lead else ""
    return (
        f'<{tag} class="{cls}" {" ".join(attrs)}>'
        f"{icon}"
        f'<span class="sb-row-label">{e(row["label"])}</span>'
        f"{right}"
        f"</{tag}>"
    )


def _subs(items: list[dict[str, Any]]) -> str:
    return "".join(_sub(index, item) for index, item in enumerate(items))


def _sub(index: int, item: dict[str, Any]) -> str:
    return (
        f'<a class="sb-sub" href="{e(item["href"])}" data-go data-sub="{e(item["id"])}"'
        f' style="--sb-i:{index}" data-tip="{e(item["label"])}">'
        f'<span class="sb-mk"><i></i><small>{e(item.get("mark", ""))}</small></span>'
        f'<span class="sb-sub-label">{e(item["label"])}</span>'
        f'<span class="sb-count">{e(item.get("note", ""))}</span></a>'
    )


def _ring(job: dict[str, Any]) -> str:
    return (
        '<span class="sb-ring">'
        '<svg viewBox="0 0 40 40"><circle class="track" cx="20" cy="20" r="16" stroke-width="3" fill="none"/>'
        f'<circle class="arc" cx="20" cy="20" r="16" stroke-dasharray="{job["done"] * 100.5:.1f} 100.5"'
        ' transform="rotate(-90 20 20)" stroke-linecap="round" stroke-width="3" fill="none"/>'
        f'<g class="ic">{_ICON_ROLL}</g></svg>'
        "</span>"
    )


def _rings(jobs: list[dict[str, Any]], prefix: str) -> str:
    """The queue as rings, for the rail: the card's rows folded to their progress."""
    return "".join(
        f'<a class="sb-job" href="{prefix}sources.html" data-tip="{e(job["name"])} · {e(job["phase"])} · {e(job["mmss"])}">'
        f"{_ring(job)}</a>"
        for job in jobs
    )


def _jobs(jobs: list[dict[str, Any]], prefix: str) -> str:
    out = []
    for index, job in enumerate(jobs):
        out.append(
            f'<a class="sb-job" href="{prefix}sources.html" data-sidebar-row data-sidebar-rail="job{index}"'
            f' data-tip="{e(job["name"])} · {e(job["mmss"])}">'
            f"{_ring(job)}"
            f'<span class="sb-job-body"><span class="sb-job-name">{_short(job["name"], 15)}</span>'
            f'<span class="sb-job-stock">{e(job["phase"])} <small>· {e(job["stock"])}</small></span></span>'
            f'<span class="sb-job-time">{e(job["mmss"])}</span></a>'
        )
    return "".join(out)


def sidebar(
    prefix: str,
    settings: Settings,
    *,
    active: str = "",
    account: tuple[str, str] = ("DC", "Curator"),
) -> str:
    lanes = _nav_lanes(prefix, settings, active)
    stages = next((row["stages"] for row in lanes if row.get("id") == "__stages"), [])
    menu = [row for row in lanes if row.get("id") != "__stages"]
    active_index = next((index for index, row in enumerate(menu) if row.get("active")), 0)
    nav = "".join(_row(index, row, stages) for index, row in enumerate(menu))
    jobs = _lab_queue(settings)
    briefs = list_briefs(settings_db(settings), limit=1)
    latest = briefs[0] if briefs else None
    fresh = f"更新于 {latest['day']}" if latest else "尚无日报"
    initials, role = account
    stage_list = "".join(_sub(index, item) for index, item in enumerate(stages))
    return f"""<aside class="sb" data-sidebar aria-label="侧栏">
  <div class="sb-scrim" data-scrim hidden></div>
  <div class="sb-plate">
    <div class="sb-top">
      <a class="sb-stamp" href="{prefix}index.html" aria-label="Discovery Lite 首页">{e(initials[0])}</a>
      <div class="sb-who"><b>{e(role)}</b><small>{e(initials)} · 本地快照</small></div>
      <button type="button" class="sb-key" data-collapse aria-controls="sb-scroll" aria-expanded="true" aria-label="收起侧栏" title="收起侧栏（N）">
        <svg viewBox="0 0 14 14" aria-hidden="true">{_ICON_KEY}</svg>
      </button>
    </div>
    <div class="sb-perf" aria-hidden="true">{"".join(f'<i style="--i:{index}"></i>' for index in range(17))}</div>
    <div class="sb-stack">
      <div class="sb-scroll" id="sb-scroll">
        <nav class="sb-nav" aria-label="主导航" style="--sb-active:{active_index}">
          <span class="sb-pill" aria-hidden="true"></span>
          <span class="sb-bar" aria-hidden="true"></span>
          {nav}
        </nav>
        <div class="sb-label sb-label-clear">Rolls</div>
        <div class="sb-rolls" data-rail="rolls" data-tip="Rolls">{stage_list}</div>
        <div class="sb-jobs" data-rail="jobs" data-tip="Lab queue">
          <div class="sb-label">Lab queue · <b>{len(jobs)}</b><span class="sb-label-note">in chemistry</span></div>
          <div class="sb-card">{_jobs(jobs, prefix)}</div>
        </div>
        <div class="sb-rings" aria-hidden="true">{_rings(jobs, prefix)}</div>
      </div>
    </div>
    <div class="sb-bottom">
      <button type="button" class="sb-newroll" data-go>
        <span class="sb-plus" aria-hidden="true"><svg viewBox="0 0 20 20">{_ICON_PLUS}</svg></span>
        <span class="sb-newroll-body"><b>Load a new roll</b><small>or <u>scan the canister</u></small></span>
      </button>
      <div class="sb-shortcuts"><kbd>N</kbd> 收起 <kbd>S</kbd> 抽屉<button type="button" class="sb-help" data-help aria-label="键盘快捷键" title="N 收起 / 展开侧栏 · S 打开 / 关闭抽屉 · Esc 关闭抽屉"><svg viewBox="0 0 20 20" aria-hidden="true">{_ICON_HELP}</svg></button></div>
    </div>
    <div class="sb-foot"><span class="sb-live" aria-hidden="true"></span><span>{e(fresh)}</span></div>
  </div>
</aside>"""


def page(
    title: str,
    body: str,
    settings: Settings,
    *,
    prefix: str = "",
    description: str = "",
    active: str = "",
    sidebar_html: str = "",
    home: bool = False,
) -> str:
    nav = [
        ("index.html", "首页", "home"),
        ("briefs/", "日报", "brief"),
        ("sources.html", "信源", "sources"),
        ("channels.html", "频道", "channels"),
        ("api.html", "API / MCP", "api"),
    ]
    links = "".join(
        f'<a href="{prefix}{href}"{" class=active" if active == key else ""}>{label}</a>'
        for href, label, key in nav
    ).replace("class=active", 'class="active"')
    has = bool(sidebar_html)
    shell = ' class="shell has-sidebar"' if has else ' class="shell"'
    toggle = (
        '<button class="nav-toggle" type="button" data-nav-toggle aria-label="打开侧栏" aria-expanded="false">'
        '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M2.5 4.5h11M2.5 8h11M2.5 11.5h7"/></svg></button>'
    )
    brand = f'<a class="brand" href="{prefix}index.html"><span class="dot"></span>Discovery Lite</a>'
    main_cls = "wrap home" if home else "wrap"
    # A plain template filled by one .format(): no CSS, JSON or caller text is re-scanned
    # for fields, so nothing a page embeds can break the shell.
    template = """<!doctype html>"""
    template += """<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · Discovery Lite</title>
<meta name="description" content="{description}">
<meta name="robots" content="index,follow">
<link rel="stylesheet" href="{prefix}assets/style.css">
<link rel="stylesheet" href="{prefix}assets/sidebar.css">
</head>
<body>
<div{shell}>
{sidebar_html}
<header class="site"><div class="wrap site-bar">
  <div class="bar-start">{toggle}{brand}</div>
  <nav class="top">{links}</nav>
</div></header>
<main class="{main_cls}">
{body}
</main>
<footer class="site"><div class="wrap">
  <p>Discovery Lite · 自托管的 AI 产业情报站 · MIT License</p>
  <p>只展示标题、摘要与原文链接；示例数据为合成内容。请自行核对每个信源的使用条款。</p>
</div></footer>
</div>
<script src="{prefix}assets/sidebar.js" defer></script>
</body>
</html>"""
    return template.format(
        title=e(title),
        description=e(description or "自托管的 AI 产业情报站：频道治理、信号源接入、结构化检索。"),
        prefix=prefix,
        shell=shell,
        sidebar_html=sidebar_html,
        toggle=toggle,
        brand=brand,
        links=links,
        main_cls=main_cls,
        body=body,
    )


def chips(items: list[str], cls: str = "") -> str:
    if not items:
        return ""
    return '<div class="chips">' + "".join(
        f'<span class="chip {cls}">{e(item)}</span>' for item in items if item
    ) + "</div>"


def signal_html(
    signal: dict[str, Any],
    *,
    prefix: str,
    settings: Settings,
    show_channel: bool = True,
) -> str:
    topics = [topic.get("label", topic.get("id", "")) for topic in signal.get("topics") or []][:4]
    channels = [item["name"] for item in signal.get("channels") or []][:2] if show_channel else []
    detail = f'{prefix}signals/{e(signal["signal_id"])}.html'
    source = signal.get("source") or {}
    meta = [e(source.get("name") or source.get("id") or ""), e(signal.get("published_at") or "")]
    if channels:
        meta.append(e(" / ".join(channels)))
    meta_html = '<span class="sep">·</span>'.join(meta)
    external = (
        f' · <a href="{e(signal.get("url"))}" target="_blank" rel="noopener noreferrer nofollow">原文 ↗</a>'
        if signal.get("url")
        else ""
    )
    return f"""<article class="signal">
  {chips(topics, "plain")}
  <h3><a href="{detail}">{e(signal["title"])}</a></h3>
  <p>{e(truncate(signal.get("summary", ""), 220))}</p>
  <div class="meta">{meta_html}{external}</div>
</article>"""


def build_site(db: Database, settings: Settings, *, limit: int = 60) -> dict[str, Any]:
    settings.ensure_dirs()
    site_dir = settings.site_dir
    # Regenerated page trees must not keep stale pages for removed signals.
    for name in ("channels", "signals"):
        target = site_dir / name
        if target.is_dir() and site_dir in target.parents:
            shutil.rmtree(target)
    assets_dir = site_dir / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)
    (assets_dir / "style.css").write_text(CSS.strip() + "\n", encoding="utf-8")
    frontend = Path(__file__).resolve().parent / "frontend"
    for name in ("sidebar.js", "sidebar.css"):
        shutil.copyfile(frontend / name, assets_dir / name)

    channels = list_channels(db)
    latest = search_signals(db, settings=settings, limit=min(limit, 200), compact=True)
    briefs = list_briefs(db, limit=12)
    latest_brief = briefs[0] if briefs else None
    total = latest["total"]
    sources = db.query_one("SELECT COUNT(*) AS n FROM sources")
    source_count = int(sources["n"]) if sources else 0

    brief_block = '<div class="brief-card card"><div><div class="kicker">Latest brief</div><h2>暂无日报</h2><p class="date">运行 make brief 生成第一份日报。</p></div></div>'
    if latest_brief:
        brief_block = f"""<div class="brief-card card">
  <div>
    <div class="kicker">Latest brief</div>
    <h2>{e(latest_brief["title"])}</h2>
    <p class="date">{e(latest_brief["day"])} · {e(latest_brief["kind"])}</p>
    <div class="stats">
      <div class="stat"><b>{total}</b><span>信号</span></div>
      <div class="stat"><b>{len(channels)}</b><span>频道</span></div>
      <div class="stat"><b>{source_count}</b><span>信源</span></div>
    </div>
  </div>
  <a class="button" href="{e(latest_brief["html_path"].replace(str(site_dir) + "/", ""))}">阅读日报 →</a>
</div>"""

    channel_cards = "".join(
        f"""<a class="channel-card card" href="channels/{e(channel["channel_id"])}.html">
  <h3>{e(channel["name"])}</h3>
  <p>{e(truncate(channel["description"], 70))}</p>
  <span class="count">{channel["signal_count"]} 条信号</span>
</a>"""
        for channel in channels
    ) or '<div class="card empty">还没有频道。运行 make seed 载入示例频道。</div>'

    latest_html = "".join(
        signal_html(signal, prefix="", settings=settings) for signal in latest["signals"]
    ) or '<div class="empty">还没有信号。运行 make seed 或 make collect。</div>'

    app_link = ""
    if (site_dir / "app" / "index.html").is_file():
        app_link = '<a class="button" href="app/">打开工作台 →</a>'

    body = f"""<section class="hero">
  <div>
    <div class="kicker">Curated signals · 频道治理</div>
    <h1 class="hero-title">把「对这条业务线重要的信息」筛出来。</h1>
    <p class="lede">Discovery Lite 是一个可自托管的 AI 产业情报站：示例源开箱即用，频道规则可解释，接入 Agent 帮你安全地加源，REST 与 MCP 让 agent 直接取数。</p>
    {app_link}
  </div>
  {brief_block}
</section>

<div class="section-head"><h2>频道</h2><span class="hint">专有源 ∪ 共享池规则 · 排除规则优先</span></div>
<div class="grid">{channel_cards}</div>

<div class="section-head"><h2>最新信号</h2><span class="hint">共 {total} 条 · 按发布时间排序</span></div>
<div class="list">{latest_html}</div>"""

    (site_dir / "index.html").write_text(
        page(
            "AI 产业情报",
            body,
            settings,
            active="home",
            sidebar_html=sidebar("", settings, active="signals"),
            home=True,
        ),
        encoding="utf-8",
    )

    channels_dir = site_dir / "channels"
    for channel in channels:
        detail = _render_channel(db, settings, channel)
        channels_dir.mkdir(parents=True, exist_ok=True)
        (channels_dir / f"{channel['channel_id']}.html").write_text(detail, encoding="utf-8")

    signals_dir = site_dir / "signals"
    signals_dir.mkdir(parents=True, exist_ok=True)
    for signal in latest["signals"]:
        full = get_signal(db, signal["signal_id"], settings=settings)
        if not full:
            continue
        (signals_dir / f"{signal['signal_id']}.html").write_text(
            _render_signal(full, settings), encoding="utf-8"
        )

    _write_feed(db, settings, latest["signals"])
    _write_api_page(settings)
    _write_source_manager(db, settings)
    _write_channel_studio(db, settings)
    _write_briefs_index(db, settings)
    write_safelight_snapshot(db, settings)
    return {
        "pages": 5 + len(channels) + len(latest["signals"]),
        "channels": len(channels),
        "signals": len(latest["signals"]),
        "site_dir": str(site_dir),
    }


def _render_channel(db: Database, settings: Settings, channel: dict[str, Any]) -> str:
    result = search_signals(db, settings=settings, channel=channel["channel_id"], limit=100, compact=True)
    items = "".join(
        signal_html(signal, prefix="../", settings=settings, show_channel=False)
        for signal in result["signals"]
    ) or '<div class="empty">这个频道暂时没有信号。</div>'
    body = f"""<div class="breadcrumb"><a href="../index.html">← 首页</a> / 频道</div>
<div class="kicker">Channel</div>
<h1 class="detail-title">{e(channel["name"])}</h1>
<p class="detail-summary">{e(channel["description"])}</p>
<p class="meta">{channel["signal_count"]} 条信号 · 地区池：{e(" / ".join(channel["regions"]) or "不限")}</p>
<div class="section-head"><h2>信号</h2><span class="hint">每条都带命中原因（matchedVia）</span></div>
<div class="list">{items}</div>"""
    return page(
        channel["name"],
        body,
        settings,
        prefix="../",
        active="signals",
        sidebar_html=sidebar("../", settings, active="signals"),
    )


def _render_signal(signal: dict[str, Any], settings: Settings) -> str:
    topics = [topic.get("label", topic.get("id", "")) for topic in signal.get("topics") or []]
    entities = [entity.get("name", entity.get("id", "")) for entity in signal.get("entities") or []]
    regions = [f"地区:{r}" for r in signal.get("regions") or []]
    channel_blocks = ""
    for membership in signal.get("channels") or []:
        reasons = []
        for via in membership.get("matched_via") or []:
            if via.get("kind") == "dedicated":
                reasons.append(f'专有源 · {via.get("sourceId", "")}')
            else:
                hits = []
                for detail in via.get("details") or []:
                    hits.extend(detail.get("hits") or [])
                reasons.append(f'{via.get("ruleName") or via.get("ruleId", "规则")} · {", ".join(hits[:4])}')
        channel_blocks += (
            f'<li><a href="../channels/{e(membership["channel_id"])}.html">{e(membership["name"])}</a>'
            f'<div class="meta">{e("；".join(reasons))}</div></li>'
        )
    evidence = "".join(
        f'<blockquote>{e(item.get("snippet", ""))}<div class="meta">{e(item.get("kind", ""))} · {e(item.get("term", ""))}</div></blockquote>'
        for item in signal.get("evidence") or []
    )
    source = signal.get("source") or {}
    summary_zh = (signal.get("analysis") or {}).get("summary_zh") if isinstance(signal.get("analysis"), dict) else ""
    body = f"""<div class="breadcrumb"><a href="../index.html">← 首页</a> / 条目</div>
{chips(topics + entities + regions)}
<h1 class="detail-title">{e(signal["title"])}</h1>
<p class="detail-summary">{e(signal.get("summary", ""))}</p>
<p class="meta">{e(source.get("name", ""))} · {e(signal.get("published_at", ""))} · {e(signal.get("content_type", ""))}{f' · <a href="{e(signal.get("url"))}" target="_blank" rel="noopener noreferrer nofollow">阅读原文 ↗</a>' if signal.get("url") else ""}</p>
{f'<p class="lede">{e(summary_zh)}</p>' if summary_zh else ''}
<div class="card pad evidence">
  <div class="kicker">Why it is here</div>
  <p class="meta">相关度 {signal.get("relevance", 0)} · 方法 {e((signal.get("analysis") or {}).get("method", "rules"))}</p>
  <ul>{channel_blocks or "<li>未进入任何频道</li>"}</ul>
  {evidence}
</div>"""
    return page(
        signal["title"],
        body,
        settings,
        prefix="../",
        active="signals",
        sidebar_html=sidebar("../", settings, active="signals"),
    )


def _write_feed(db: Database, settings: Settings, signals: list[dict[str, Any]]) -> None:
    now = datetime.now(timezone.utc)
    items = []
    for signal in signals[:50]:
        published = datetime.fromtimestamp(
            signal["published_at_ms"] / 1000, tz=timezone.utc
        )
        link = signal.get("url") or f"{settings.public_base_url}/signals/{signal['signal_id']}.html"
        items.append(
            f"""<item>
  <title>{e(signal["title"])}</title>
  <link>{e(link)}</link>
  <guid isPermaLink="false">{e(signal["signal_id"])}</guid>
  <pubDate>{format_datetime(published)}</pubDate>
  <description>{e(truncate(signal.get("summary", ""), 300))}</description>
</item>"""
        )
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel>
<title>Discovery Lite</title>
<link>{e(settings.public_base_url)}</link>
<description>Curated AI industry signals. Titles, excerpts and links only.</description>
<language>zh-CN</language>
<lastBuildDate>{format_datetime(now)}</lastBuildDate>
{''.join(items)}
</channel></rss>"""
    (settings.site_dir / "feed.xml").write_text(xml, encoding="utf-8")


def clean_generated(site_dir: Path) -> None:
    """Remove generated subdirectories; never touch files outside site_dir."""
    for name in ("channels", "signals", "briefs"):
        target = site_dir / name
        if target.is_dir() and site_dir in target.parents:
            shutil.rmtree(target)


def _with_sidebar(template: str, payload: str, marker: str, rail: str) -> str:
    """Fill a workbench template and drop the site's rail into its shell.

    The snapshot goes in last on purpose: source titles and JSON are user data, and the
    rail's own markup is the only thing that should ever be matched inside the template.
    """
    if '<div class="shell has-sidebar">' in template:
        page = template
    else:
        page = template.replace('<div class="shell">', f'<div class="shell has-sidebar">\n{rail}', 1)
    return page.replace(marker, payload)


def _write_source_manager(db: Database, settings: Settings) -> None:
    """Render the local-only source workbench with an embedded snapshot.

    The page never calls the API: edits live in browser localStorage, and the
    user exports a seed file when they want the collector to pick them up.
    """
    frontend = Path(__file__).resolve().parent / "frontend"
    assets = settings.site_dir / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    for name in ("source-manager.js", "source-manager.css"):
        shutil.copyfile(frontend / name, assets / name)

    generated_at = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M")
    try:
        sources_file = str(settings.sources_file.relative_to(settings.root))
    except ValueError:
        sources_file = str(settings.sources_file)
    snapshot = {
        "version": 1,
        "generated_at": generated_at,
        "sources_file": sources_file,
        "sources": list_sources(db),
    }
    payload = json.dumps(snapshot, ensure_ascii=False, indent=2).replace("</", "<\\/")
    (settings.site_dir / "sources.json").write_text(payload + "\n", encoding="utf-8")

    template = (frontend / "sources.html").read_text(encoding="utf-8")
    (settings.site_dir / "sources.html").write_text(
        _with_sidebar(template, payload, "__SOURCES_JSON__", sidebar("", settings, active="sources")),
        encoding="utf-8",
    )


def _write_channel_studio(db: Database, settings: Settings) -> None:
    """Render the local-only channel rule workbench with a sample signal set."""
    frontend = Path(__file__).resolve().parent / "frontend"
    assets = settings.site_dir / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    for name in ("channel-studio.js", "channel-studio.css"):
        shutil.copyfile(frontend / name, assets / name)

    try:
        channels_file = str(settings.channels_file.relative_to(settings.root))
    except ValueError:
        channels_file = str(settings.channels_file)
    sample = search_signals(db, settings=settings, limit=120, compact=True)
    snapshot = {
        "version": 1,
        "generated_at": datetime.now().astimezone().strftime("%Y-%m-%d %H:%M"),
        "channels_file": channels_file,
        "channels": export_channels(db),
        "sources": [
            {
                "source_id": source["source_id"],
                "name": source["name"],
                "type": source["type"],
                "tier": source["tier"],
                "enabled": source["enabled"],
            }
            for source in list_sources(db)
        ],
        "signals": [
            {
                "signal_id": signal["signal_id"],
                "title": signal.get("title") or "",
                "summary": signal.get("summary") or "",
                "url": signal.get("url") or "",
                "source": signal.get("source") or {},
                "content_type": signal.get("content_type") or "article",
                "published_at": signal.get("published_at") or "",
                "regions": signal.get("regions") or [],
                "topics": signal.get("topics") or [],
                "entities": signal.get("entities") or [],
                "channels": signal.get("channels") or [],
            }
            for signal in sample["signals"]
        ],
    }
    payload = json.dumps(snapshot, ensure_ascii=False, indent=2).replace("</", "<\\/")
    (settings.site_dir / "channels.json").write_text(payload + "\n", encoding="utf-8")
    template = (frontend / "channels.html").read_text(encoding="utf-8")
    (settings.site_dir / "channels.html").write_text(
        _with_sidebar(template, payload, "__CHANNELS_JSON__", sidebar("", settings, active="channels")),
        encoding="utf-8",
    )


def _write_briefs_index(db: Database, settings: Settings) -> None:
    rows = list_briefs(db, limit=40)
    items = "".join(
        f"""<li><a href="{e(Path(row["html_path"]).name)}"><strong>{e(row["title"])}</strong></a>
<div class="meta">{e(row["kind"])} · {e(row["day"])}</div></li>"""
        for row in rows
    ) or '<div class="empty">还没有日报。运行 make brief。</div>'
    body = f"""<div class="kicker">Archive</div>
<h1 class="detail-title">日报与周报</h1>
<p class="lede">每份日报只保留标题、摘要与原文链接，便于归档与检索。</p>
<div class="section-head"><h2>归档</h2><span class="hint">{len(rows)} 份</span></div>
<div class="list"><ul class="prose" style="padding:16px 20px">{items}</ul></div>"""
    target = settings.site_dir / "briefs"
    target.mkdir(parents=True, exist_ok=True)
    (target / "index.html").write_text(
        page(
            "日报与周报",
            body,
            settings,
            prefix="../",
            active="brief",
            sidebar_html=sidebar("../", settings, active="brief"),
        ),
        encoding="utf-8",
    )


def _write_api_page(settings: Settings) -> None:
    base = settings.public_base_url
    mcp_config = """{
  "mcpServers": {
    "discovery-lite": {
      "command": "python",
      "args": ["-m", "app.mcp_server"],
      "cwd": "/path/to/discovery-lite"
    }
  }
}"""
    endpoints = [
        ("GET /api/health", "服务状态与计数"),
        ("GET /api/taxonomy", "主题与实体词表"),
        ("GET /api/channels", "频道列表与信号数"),
        ("GET /api/channels/{id}", "频道详情与最新信号"),
        ("GET /api/signals", "结构化检索：channel / region / content_type / topic / entity / q / since / until / limit / offset"),
        ("GET /api/signals/{id}", "单条信号、证据与命中原因"),
        ("GET /api/stats", "按 channel / region / content_type / topic / entity 聚合"),
        ("GET /api/sources", "示例源与状态（只读）"),
        ("GET /api/briefs/latest?kind=daily", "最新日报"),
        ("POST /api/onboarding/probe", "接入 Agent：探测 URL（需 ADMIN_TOKEN）"),
        ("POST /api/onboarding/trial", "接入 Agent：试跑候选（需 ADMIN_TOKEN）"),
        ("POST /api/onboarding/sources", "接入 Agent：保存源（需 ADMIN_TOKEN）"),
        ("POST /mcp", "MCP JSON-RPC（只读工具）"),
    ]
    rows = "".join(f"<tr><td><code>{e(path)}</code></td><td>{e(desc)}</td></tr>" for path, desc in endpoints)
    body = f"""<div class="kicker">Read-only by default</div>
<h1 class="detail-title">REST API 与 MCP</h1>
<p class="lede">API 只返回标题、摘要、原文链接与元数据，不返回全文。MCP server 复用同一套查询，工具面只读。</p>

<div class="section-head"><h2>端点</h2><span class="hint">OpenAPI: {e(base)} 的 API 服务 /docs</span></div>
<div class="card pad">
<table style="width:100%;border-collapse:collapse;font-size:14px">
<thead><tr style="text-align:left;color:var(--muted)"><th style="padding:8px 6px">路径</th><th>说明</th></tr></thead>
<tbody>{rows}</tbody>
</table>
</div>

<div class="section-head"><h2>检索示例</h2><span class="hint">curl</span></div>
<pre class="card pad" style="overflow:auto;font-size:13px">curl "{e(base)}/api/signals?channel=legal&since=7d&limit=20"
curl "{e(base)}/api/stats?group_by=region"</pre>

<div class="section-head"><h2>Claude Desktop / Claude Code</h2><span class="hint">stdio MCP</span></div>
<pre class="card pad" style="overflow:auto;font-size:13px">{e(mcp_config)}</pre>

<div class="section-head"><h2>工具</h2></div>
<div class="grid">
  <div class="card pad"><strong>search_signals</strong><p class="meta">频道 / 地区 / 类型 / 主题 / 实体 / 时间窗</p></div>
  <div class="card pad"><strong>get_signal</strong><p class="meta">证据、相关度、matchedVia</p></div>
  <div class="card pad"><strong>list_channels / get_channel</strong><p class="meta">频道治理视图</p></div>
  <div class="card pad"><strong>stats</strong><p class="meta">按 channel / region / type 聚合</p></div>
  <div class="card pad"><strong>get_brief / list_briefs</strong><p class="meta">日报与周报</p></div>
  <div class="card pad"><strong>list_sources / list_entities</strong><p class="meta">信源与实体词表</p></div>
</div>

<p class="meta" style="margin-top:26px">接入 Agent 的写接口默认关闭，只有设置 ADMIN_TOKEN 后才可用；所有用户提交的 URL 都经过 SSRF 防护。</p>"""
    (settings.site_dir / "api.html").write_text(
        page("API 与 MCP", body, settings, active="api", sidebar_html=sidebar("", settings, active="api")),
        encoding="utf-8",
    )


def format_day(ms: int, tz: str) -> str:
    return format_ms(ms, tz)[:10]
