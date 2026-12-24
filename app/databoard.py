"""Industry data board: independent snapshots for the workbench's data page.

Benchmark scores retain their publisher's units. Ecosystem rankings use one
declared metric per list; no cross-provider synthetic score is produced.
Everything here is read-only public data, refreshed by the daily pipeline and
served as one JSON document (``/api/board``).
"""

from __future__ import annotations

import http.client
import json
import math
import re
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup, SoupStrainer, Tag

from .board_profiles import translate_public
from .boards import merge_board_snapshot
from .config import Settings
from .util import load_json

TIMEOUT = 15
CN_TZ = timezone(timedelta(hours=8))

HF_BENCHMARKS = (
    ("swe", "SWE-bench Verified", "SWE-bench/SWE-bench_Verified", "解决率 %"),
    ("hle", "Humanity's Last Exam", "cais/hle", "准确率 %"),
)
BOARD_PERIODS = {"daily": "今日", "weekly": "本周", "monthly": "本月"}
FUNDING_INDUSTRIES = {"ai": "AI", "ai-agents": "AI 智能体"}

# AI 产业链标的：算力芯片、云与大模型、光模块、AI 服务器、国产替代。
# (代码, 市场, 品牌域名)
TICKERS: tuple[tuple[str, str, str], ...] = (
    ("usCEG", "美股", "constellationenergy.com"),
    ("usVST", "美股", "vistracorp.com"),
    ("usETN", "美股", "eaton.com"),
    ("usVRT", "美股", "vertiv.com"),
    ("usDELL", "美股", "dell.com"),
    ("usEQIX", "美股", "equinix.com"),
    ("usNVDA", "美股", "nvidia.com"),
    ("usAMD", "美股", "amd.com"),
    ("usANT", "美股", "anthropic.com"),
    ("usTSM", "美股", "tsmc.com"),
    ("usMU", "美股", "micron.com"),
    ("usARM", "美股", "arm.com"),
    ("usMRVL", "美股", "marvell.com"),
    ("usMSFT", "美股", "microsoft.com"),
    ("usGOOGL", "美股", "google.com"),
    ("usAMZN", "美股", "amazon.com"),
    ("usMETA", "美股", "meta.com"),
    ("usAAPL", "美股", "apple.com"),
    ("usORCL", "美股", "oracle.com"),
    ("usTSLA", "美股", "tesla.com"),
    ("usPLTR", "美股", "palantir.com"),
    ("usCRWV", "美股", "coreweave.com"),
    ("usSNOW", "美股", "snowflake.com"),
    ("sh688256", "A股", "cambricon.com"),
    ("sh600900", "A股", "cypc.com.cn"),
    ("sh601985", "A股", "cnnp.com.cn"),
    ("sz002837", "A股", "envicool.com"),
    ("sz002335", "A股", "kehua.com"),
    ("sh688836", "A股", "unitree.com"),
    ("sh688041", "A股", "haiguang.com"),
    ("sh688795", "A股", "mthreads.com"),
    ("sh688802", "A股", "metax-tech.com"),
    ("sh688981", "A股", "smics.com"),
    ("sz300308", "A股", "innolight.com"),
    ("sz300502", "A股", "eoptolink.com"),
    ("sz000977", "A股", "inspur.com"),
    ("sh601138", "A股", "fii-foxconn.com"),
    ("sz002230", "A股", "iflytek.com"),
    ("sz300418", "A股", "kunlun.com"),
    ("sh601360", "A股", "360.cn"),
    ("hk02513", "港股", "z.ai"),
    ("hk00002", "港股", "clpgroup.com"),
    ("hk01816", "港股", "cgnpower.com"),
    ("hk00100", "港股", "minimaxi.com"),
    ("hk06082", "港股", "birentech.com"),
    ("hk09903", "港股", "iluvatar.com"),
)


def now_iso() -> str:
    return datetime.now(CN_TZ).isoformat(timespec="seconds")


def _get(url: str, *, params: dict[str, Any] | None = None, headers: dict[str, str] | None = None,
         timeout: int = TIMEOUT) -> bytes:
    if params:
        url = f"{url}?{urllib.parse.urlencode(params, doseq=True)}"
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Discovery-One/1.0 (+https://github.com/bruceyan1028/discovery-one)",
            **(headers or {}),
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data = response.read(6 * 1024 * 1024 + 1)
        if len(data) > 6 * 1024 * 1024:
            raise ValueError("Board response too large")
        return data


def _get_json(url: str, **kwargs: Any) -> Any:
    return json.loads(_get(url, **kwargs))


def fetch_benchmark(key: str, name: str, dataset: str, metric: str) -> dict[str, Any]:
    board: dict[str, Any] = {
        "key": key,
        "name": name,
        "metric": metric,
        "sourceUrl": f"https://huggingface.co/datasets/{dataset}/embed/leaderboard",
        "updatedAt": "",
        "rows": [],
        "error": "",
    }
    try:
        data = _get_json(f"https://huggingface.co/api/datasets/{dataset}/leaderboard")
        if not isinstance(data, list):
            raise ValueError("榜单接口没有返回列表")
        for item in data:
            value = item.get("value")
            model_id = str(item.get("modelId") or "")
            if not model_id or not isinstance(value, (int, float)):
                continue
            board["rows"].append(
                {
                    "rank": item.get("rank"),
                    "name": model_id.split("/")[-1],
                    "modelId": model_id,
                    "value": value,
                    "verified": bool(item.get("verified")),
                    "url": (item.get("source") or {}).get("url") or f"https://huggingface.co/{model_id}",
                }
            )
            if len(board["rows"]) >= 100:
                break
        if not board["rows"]:
            raise ValueError("没有有效成绩")
        board["updatedAt"] = now_iso()
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, TypeError) as exc:
        board["error"] = str(exc)
    return board


def fetch_benchmark_sizes(boards: list[dict[str, Any]]) -> None:
    """Read total parameter counts from HF model metadata; unknown stays unknown."""
    ids = {row["modelId"] for board in boards for row in board.get("rows", [])}

    def read(model_id: str) -> tuple[str, float | None]:
        try:
            item = _get_json(f"https://huggingface.co/api/models/{model_id}", params={"expand[]": "safetensors"})
            total = (item.get("safetensors") or {}).get("total")
            return model_id, round(float(total) / 1e9, 2) if total is not None else None
        except (urllib.error.URLError, TimeoutError, OSError, ValueError, TypeError):
            return model_id, None

    with ThreadPoolExecutor(max_workers=8) as pool:
        sizes = dict(pool.map(read, sorted(ids)))
    for board in boards:
        for row in board.get("rows", []):
            row["paramsB"] = sizes.get(row["modelId"])


def parse_github_trending(html: str) -> list[dict[str, Any]]:
    soup = BeautifulSoup(html, "html.parser", parse_only=SoupStrainer("article"))
    rows = []
    for article in soup.select("article.Box-row")[:15]:
        title = article.select_one("h2 a[href]")
        if not title:
            continue
        name = " ".join(title.get_text(" ", strip=True).split()).replace(" / ", "/")
        href = title.get("href") or ""
        description = article.select_one("p")
        stars = article.select_one("a[href$='/stargazers']")
        forks = article.select_one("a[href$='/forks']")
        today = article.select_one("span.d-inline-block.float-sm-right")
        language = article.select_one("[itemprop='programmingLanguage']")
        # The small avatars on Trending are contributors, not the project owner.
        owner = href.strip("/").split("/")[0]
        rows.append(
            {
                "name": name,
                "url": f"https://github.com{href}",
                "description": " ".join((description.get_text(" ", strip=True) if description else "").split()),
                "language": language.get_text(" ", strip=True) if language else "",
                "stars": _digits(stars.get_text(strip=True) if stars else ""),
                "forks": _digits(forks.get_text(strip=True) if forks else ""),
                "periodStars": _digits(today.get_text(" ", strip=True) if today else ""),
                "avatarUrl": f"https://github.com/{owner}.png?size=64" if re.fullmatch(r"[\w-]+", owner) else "",
            }
        )
    soup.clear(decompose=True)
    return rows


def _digits(text: str) -> int:
    match = re.search(r"([\d,]+)", text or "")
    return int(match.group(1).replace(",", "")) if match else 0


def fetch_github() -> dict[str, Any]:
    board: dict[str, Any] = {"sourceUrl": "https://github.com/trending", "updatedAt": "", "periods": [], "error": ""}
    for period, label in BOARD_PERIODS.items():
        section: dict[str, Any] = {"key": period, "name": label, "metric": f"{label}新增 Stars", "rows": [], "error": ""}
        try:
            html = _get(board["sourceUrl"], params={"since": period}, headers={"User-Agent": "Mozilla/5.0"})
            section["rows"] = parse_github_trending(html.decode("utf-8", errors="replace"))
            if not section["rows"]:
                raise ValueError("GitHub Trending 未返回仓库")
        except (urllib.error.URLError, TimeoutError, OSError, ValueError, TypeError) as exc:
            section["error"] = str(exc)
        board["periods"].append(section)
    if any(section["rows"] for section in board["periods"]):
        translate_public("github", (r for p in board["periods"] for r in p["rows"]))
        board["updatedAt"] = now_iso()
    else:
        board["error"] = "GitHub Trending 时间榜均不可用"
    return board


def _hf_fields(kind: str) -> list[str]:
    fields = ["author", "createdAt", "likes", "trendingScore"]
    if kind == "spaces":
        return fields + ["cardData"]
    return fields + ["downloads", "pipeline_tag" if kind == "models" else "tags"]


def _hf_intro(kind: str, item: dict[str, Any]) -> dict[str, str]:
    """The Hub exposes different metadata for each resource type."""
    if kind == "spaces":
        card = item.get("cardData")
        if isinstance(card, dict) and isinstance(card.get("short_description"), str):
            if summary := card["short_description"].strip():
                return {"description": summary[:300]}
    if kind == "models" and item.get("pipeline_tag"):
        task = str(item["pipeline_tag"])[:100]
        return {"task": task, "description": f"A model for {task.replace('-', ' ')}."}
    if kind == "datasets":
        values = item.get("tags")
        tags = [tag for tag in values if isinstance(tag, str)] if isinstance(values, list) else []
        types = [t.split(":", 1)[1] for t in tags if t.startswith("modality:")][:4]
        formats = [t.split(":", 1)[1] for t in tags if t.startswith("format:")][:3]
        tasks = [t.split(":", 1)[1].replace("-", " ") for t in tags if t.startswith("task_categories:")][:2]
        if tasks:
            return {"task": ", ".join(tasks), "description": f"A dataset for {' and '.join(tasks)}."}
        if types or formats:
            label = ", ".join(types) or "Hugging Face"
            fmt = " in " + ", ".join(formats) + " format" if formats else ""
            return {"description": f"A {label} dataset{fmt}."}
    return {}


def _hf_candidates(kind: str, order: str) -> list[dict[str, Any]]:
    data = _get_json(
        f"https://huggingface.co/api/{kind}",
        params={"sort": order, "direction": "-1", "limit": 1000, "expand[]": _hf_fields(kind)},
    )
    if not isinstance(data, list):
        raise ValueError("HF API 未返回列表")
    return [item for item in data if isinstance(item, dict)]


def _hf_periods(kind: str, now: datetime) -> list[dict[str, Any]]:
    # A busy Hub can create the entire newest page in minutes. A month cannot be
    # reconstructed from that page alone. Keep each window's last good data if
    # its source failed, even when a sibling window can advance.
    candidates = {}
    available = set()
    prefix = "" if kind == "models" else f"/{kind}"
    for order in ("trendingScore", "createdAt"):
        try:
            items = _hf_candidates(kind, order)
        except (OSError, http.client.HTTPException, ValueError, TypeError):
            continue
        for item in items:
            repo = item.get("id")
            if not isinstance(repo, str) or not re.fullmatch(r"[\w.-]+(?:/[\w.-]+)?", repo):
                continue
            try:
                created = datetime.fromisoformat(str(item.get("createdAt")).replace("Z", "+00:00"))
                age = now - created
            except (ValueError, TypeError):
                continue
            if not timedelta(0) <= age <= timedelta(days=30):
                continue
            intro = _hf_intro(kind, item)
            if not intro:
                continue  # Empty repositories have no public task or description yet.
            available.add(order)
            row = {
                **intro,
                "repo": repo,
                "name": repo.split("/")[-1],
                "owner": str(item.get("author") or repo.split("/")[0]),
                "url": f"https://huggingface.co{prefix}/{repo}",
                "createdAt": created.date().isoformat(),
            }
            for field, source in (("likes", "likes"), ("downloads", "downloads"), ("trending", "trendingScore")):
                value = item.get(source)
                row[field] = value if isinstance(value, (int, float)) and math.isfinite(value) else None
            candidates[repo] = (created, row)
    # Use task metadata to break ties between dataset uploads with identical engagement.
    def rank(pair: tuple[datetime, dict[str, Any]]) -> tuple:
        created, row = pair
        return row["trending"] or 0, row["likes"] or 0, bool(row.get("task")), created

    ranked = sorted(candidates.values(), key=rank, reverse=True)
    periods = []
    for days, key in ((1, "daily"), (7, "weekly"), (30, "monthly")):
        if ("createdAt" if days == 1 else "trendingScore") not in available:
            continue
        rows = []
        cutoff = now - timedelta(days=days)
        for created, row in ranked:
            if created >= cutoff:
                rows.append(row.copy())
            if len(rows) == 10:
                break
        if rows:
            periods.append({"key": key, "name": BOARD_PERIODS[key], "items": rows})
    return periods


def fetch_hf_new() -> dict[str, Any]:
    """Rank releases in each creation window. Community trending is a separate feed."""
    board: dict[str, Any] = {
        "sourceUrl": "https://huggingface.co/models?sort=createdAt",
        "updatedAt": "",
        "periods": [],
        "error": "",
    }
    now = datetime.now(timezone.utc)
    for kind in ("models", "spaces", "datasets"):
        section: dict[str, Any] = {"key": kind, "label": kind.title(), "periods": [], "error": ""}
        try:
            section["periods"] = _hf_periods(kind, now)
            translate_public(kind, (r for p in section["periods"] for r in p["items"]))
        except (OSError, http.client.HTTPException, ValueError, TypeError, AttributeError) as exc:
            section["error"] = str(exc)
        board["periods"].append(section)
    if any(section["periods"] for section in board["periods"]):
        board["updatedAt"] = now_iso()
        for section in board["periods"]:
            for period in section["periods"]:
                period["updatedAt"] = board["updatedAt"]
    else:
        board["error"] = "HF 新发布项目不可用"
    return board


def fetch_hf_trending(limit: int = 12, kind: str = "models") -> dict[str, Any]:
    """Community trending models — the board's model ranking when no AA key is set."""
    board: dict[str, Any] = {
        "sourceUrl": f"https://huggingface.co/{kind}?sort=trending",
        "metric": "社区热度",
        "updatedAt": "",
        "rows": [],
        "error": "",
    }
    try:
        data = _get_json(
            f"https://huggingface.co/api/{kind}",
            params={
                "sort": "trendingScore",
                "direction": "-1",
                "limit": limit,
                "expand[]": _hf_fields(kind),
            },
        )
        for item in data if isinstance(data, list) else []:
            repo = str(item.get("id") or "")
            if not repo:
                continue
            board["rows"].append(
                {
                    **_hf_intro(kind, item),
                    "name": repo.split("/")[-1],
                    "modelId": repo,
                    "repo": repo,
                    "createdAt": str(item.get("createdAt") or "")[:10],
                    "owner": str(item.get("author") or repo.split("/")[0]),
                    "task": str(item.get("pipeline_tag") or ""),
                    "likes": item.get("likes"),
                    "downloads": item.get("downloads"),
                    "trending": item.get("trendingScore"),
                    "url": f"https://huggingface.co/{'' if kind == 'models' else kind + '/'}{repo}",
                }
            )
        if board["rows"]:
            translate_public(kind, board["rows"])
            board["updatedAt"] = now_iso()
        else:
            raise ValueError("HF 未返回模型")
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, TypeError) as exc:
        board["error"] = str(exc)
    return board


FUNDING_ROUNDUP = "https://recentfunding.com/blog/recently-funded-startups/"


def parse_funding_roundup(html: str) -> list[dict[str, Any]]:
    """Only sourced AI rounds in the publisher's public tables, deduplicated across lists."""
    soup = BeautifulSoup(html, "html.parser", parse_only=SoupStrainer("table"))
    events = {}
    for tr in soup.select("table tr"):
        fields = {cell["data-l"]: cell for cell in tr.select("td[data-l]")}
        if not {"Industry", "Stage", "Amount", "Announced"}.issubset(fields):
            continue
        industry = fields["Industry"].get_text(strip=True).lower()
        if industry not in FUNDING_INDUSTRIES:
            continue
        company = tr.select_one('a.co[href^="/companies/"]')
        amount = fields["Amount"].select_one('a[href^="https://"]')
        stamp = fields["Announced"].select_one("time[datetime]")
        if not company or not amount or not stamp:
            continue
        day = stamp["datetime"][:10]
        try:
            datetime.fromisoformat(day)
        except ValueError:
            continue
        stage = fields["Stage"].get_text(strip=True)
        image = company.select_one('img[src^="https://recentfunding.com/logo/"]')
        logo = image["src"] if image else ""
        if placeholder := company.select_one(".clogo"):
            placeholder.decompose()
        profile = "https://recentfunding.com" + company["href"].rstrip("/")
        events[profile, day] = {
            "company": company.get_text(" ", strip=True),
            "date": day,
            "round": stage.replace("-", " ").title() if stage != "unknown" else "未披露",
            "amountDisplay": amount.get_text(" ", strip=True),
            "industry": FUNDING_INDUSTRIES[industry],
            "profileUrl": profile,
            "url": amount["href"],
            "logoUrl": logo,
        }
    soup.clear(decompose=True)
    return sorted(events.values(), key=lambda item: item["date"], reverse=True)


def funding_history(current: dict[str, Any], fresh: dict[str, Any]) -> dict[str, Any]:
    """A short public roundup can extend but must not replace the full history."""

    def identity(row: dict[str, Any]) -> tuple[str, str]:
        return (row.get("profileUrl") or row.get("company") or "").rstrip("/"), row.get("date", "")

    saved = {identity(row): row for row in current.get("items", [])}
    more = {identity(row): row for row in fresh.get("items", []) if row.get("date") and row.get("url")}
    if not more.keys() - saved.keys():
        return current
    items = sorted({**more, **saved}.values(), key=lambda item: item["date"], reverse=True)
    return {**current, **fresh, "items": items[:1500]}


def _funding_day(item: Tag) -> str:
    """Read the reporting date from the heading for this group of announcements."""
    title = item.parent.find_previous_sibling()
    if title is not None and title.name == "h2":
        try:
            return datetime.strptime(title.get_text(" ", strip=True), "%b %d, %Y").date().isoformat()
        except ValueError:
            pass
    return ""


def fetch_funding(limit: int = 12) -> dict[str, Any]:
    """Recent Funding's publicly visible AI rounds (the API-key stream is opt-in)."""
    board: dict[str, Any] = {
        "sourceUrl": "https://recentfunding.com/",
        "provider": "Recent Funding 公开样本",
        "updatedAt": "",
        "items": [],
        "error": "",
    }
    try:
        try:
            html = _get("https://recentfunding.com/").decode("utf-8", errors="replace")
        except (OSError, http.client.HTTPException, ValueError):
            html = ""  # The dated public tables can still be available.
        soup = BeautifulSoup(html, "html.parser", parse_only=SoupStrainer(["h2", "ol"]))
        del html
        rows = []
        for item in soup.select("ol.ssr-rows li"):
            company = item.select_one("a.ssr-co[href]")
            amount = item.select_one("a.ssr-amt[href]")
            if not company or not amount or not amount["href"].startswith("https://"):
                continue
            name = company.get_text(" ", strip=True)
            if not re.fullmatch(r"/companies/[a-zA-Z0-9_-]+/?", company["href"]):
                continue
            # A company name alone misses announcements like "X raises ... for AI agents".
            headline = urllib.parse.unquote(urllib.parse.urlsplit(amount["href"]).path).replace("_", " ")
            named = re.search(r"\bAI\b|robot|\bchips?\b|semiconductor|intelligence", name, re.I)
            if not named and not re.search(r"\b(ai|robots?|robotics|semiconductors?)\b", headline, re.I):
                continue
            detail_url = "https://recentfunding.com" + company["href"]
            date, logo, description = _funding_day(item), "", ""
            sector = ""
            page = None
            try:
                page = BeautifulSoup(
                    _get(detail_url, headers={"User-Agent": "Discovery-One/1.0"}).decode("utf-8", "replace"),
                    "html.parser", parse_only=SoupStrainer(["time", "script", "a"]),
                )
                primary = page.select_one('a.tag[href^="/categories/"]')
                if primary:
                    sector = primary["href"].strip("/").split("/")[-1]
                date_tag = page.select_one("time[datetime]")
                if not date and date_tag:
                    date = datetime.fromisoformat(date_tag["datetime"][:10]).date().isoformat()
                for tag in page.select('script[type="application/ld+json"]'):
                    text = tag.string or ""
                    if "Organization" in text:
                        info = json.loads(text)
                        if not isinstance(info, dict) or info.get("@type") != "Organization":
                            continue
                        logo = str(info.get("logo") or "")
                        description = str(info.get("description") or "")[:360]
                        break
            except (OSError, http.client.HTTPException, ValueError):
                pass
            finally:
                if page is not None:
                    page.clear(decompose=True)
            # Headlines alone can link to a homonymous, unrelated company's profile.
            supports_ai = sector.startswith("ai-") or sector.endswith("-ai") or sector in {"ai", "robotics"}
            if not date or not (
                named or supports_ai or re.search(r"\bAI\b|artificial intelligence", description, re.I)
            ):
                continue
            stage = item.select_one(".ssr-st")
            source = item.select_one(".ssr-src")
            rows.append(
                {
                    "company": name,
                    "date": date,
                    "eventType": "融资",
                    "industry": "AI 智能体" if sector == "ai-agents" else "AI",
                    "status": "已宣布",
                    "round": stage.get_text(" ", strip=True) if stage else "",
                    "amountDisplay": amount.get_text(" ", strip=True),
                    "source": source.get_text(" ", strip=True) if source else "",
                    "url": amount["href"],
                    "logoUrl": logo,
                    "profileUrl": detail_url,
                    "description": description,
                }
            )
            if len(rows) >= limit:
                break
        soup.clear(decompose=True)
        if not rows:
            # The homepage can be an empty JS shell. The public roundup has
            # explicit sector, date, amount and a source link on each row.
            rows = parse_funding_roundup(_get(FUNDING_ROUNDUP).decode("utf-8", "replace"))[:limit]
            board["sourceUrl"] = FUNDING_ROUNDUP
        translate_public("funding", rows)
        board["items"] = rows
        board["updatedAt"] = now_iso() if rows else ""
        if not rows:
            board["error"] = "公开页面暂无 AI 融资样本"
    except (OSError, http.client.HTTPException, ValueError) as exc:
        board["error"] = str(exc)
    return board


def fetch_market_history(codes: list[str] | None = None) -> dict[str, Any]:
    """Daily closes and same-day minute prices for the AI tickers (Tencent quotes)."""
    codes = codes or [code for code, _, _ in TICKERS]
    board: dict[str, Any] = {
        "sourceUrl": "https://gu.qq.com/",
        "source": "腾讯财经",
        "updatedAt": "",
        "series": {},
        "intraday": {},
        "errors": [],
    }

    def read_history(code: str) -> tuple[str, list[dict[str, Any]]]:
        try:
            payload = _get_json(
                "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get",
                params={"param": f"{code},day,,,260,qfq"},
            )
            item = (payload.get("data") or {}).get(code) or {}
            rows = item.get("qfqday") or item.get("day") or []
            points = []
            for row in rows:
                try:
                    points.append(
                        {
                            "date": str(row[0]),
                            "close": float(row[2]),
                            "volume": float(row[5]) if len(row) > 5 else 0.0,
                        }
                    )
                except (IndexError, TypeError, ValueError):
                    continue
            return code, points
        except (urllib.error.URLError, TimeoutError, OSError, ValueError, TypeError):
            return code, []

    with ThreadPoolExecutor(max_workers=8) as pool:
        for code, points in pool.map(read_history, codes):
            if points:
                board["series"][code] = points

    def read_intraday(code: str) -> tuple[str, dict[str, Any]]:
        try:
            endpoint = "usMinute" if code.startswith("us") else "minute"
            payload = _get_json(f"https://web.ifzq.gtimg.cn/appstock/app/{endpoint}/query", params={"code": code})
            data = ((payload.get("data") or {}).get(code) or {}).get("data") or {}
            day = str(data.get("date") or "")
            if len(day) != 8 or not day.isdigit():
                return code, {}
            points = []
            for line in data.get("data") or []:
                parts = str(line).split()
                if len(parts) < 2 or not re.fullmatch(r"(?:[01]\d|2[0-3])[0-5]\d", parts[0]):
                    continue
                try:
                    price = float(parts[1])
                    if math.isfinite(price) and price > 0:
                        points.append({"time": f"{parts[0][:2]}:{parts[0][2:]}", "price": price})
                except ValueError:
                    continue
            if len(points) < 2:
                return code, {}
            tz = "America/New_York" if code.startswith("us") else "Asia/Hong_Kong" if code.startswith("hk") else "Asia/Shanghai"
            return code, {
                "date": f"{day[:4]}-{day[4:6]}-{day[6:]}",
                "points": points,
                "timezone": tz,
                "source": "腾讯财经",
            }
        except (urllib.error.URLError, TimeoutError, OSError, ValueError, TypeError):
            return code, {}

    with ThreadPoolExecutor(max_workers=8) as pool:
        board["intraday"] = {code: value for code, value in pool.map(read_intraday, codes) if value}
    if board["series"]:
        board["updatedAt"] = now_iso()
    return board


def build_board(settings: Settings | None = None) -> dict[str, Any]:
    benchmarks = [fetch_benchmark(*spec) for spec in HF_BENCHMARKS]
    fetch_benchmark_sizes(benchmarks)
    return {
        "generatedAt": now_iso(),
        "benchmarks": benchmarks,
        "github": fetch_github(),
        "hfNew": fetch_hf_new(),
        "hfTrending": fetch_hf_trending(),
        "funding": fetch_funding(),
        "market": fetch_market_history(),
        "tickers": [{"code": code, "market": market, "domain": domain} for code, market, domain in TICKERS],
    }


def keep_last_good(payload: dict[str, Any], old: dict[str, Any] | None) -> dict[str, Any]:
    """A source that failed this run keeps its previous rows instead of blanking the card."""
    if not old:
        return payload
    merged = dict(payload)
    old_benchmarks = {row.get("key"): row for row in old.get("benchmarks") or []}
    merged["benchmarks"] = [
        old_benchmarks.get(row["key"], row) if not row["rows"] and old_benchmarks.get(row["key"], {}).get("rows") else row
        for row in payload.get("benchmarks") or old.get("benchmarks") or []
    ]
    previous_github = old.get("github") or {}
    current_github = dict(payload.get("github") or previous_github)
    old_periods = {row.get("key"): row for row in previous_github.get("periods") or []}
    current_github["periods"] = [
        old_periods.get(row["key"], row) if not row["rows"] and old_periods.get(row["key"], {}).get("rows") else row
        for row in current_github.get("periods") or []
    ]
    merged["github"] = current_github
    if not (payload.get("hfTrending") or {}).get("rows") and (old.get("hfTrending") or {}).get("rows"):
        merged["hfTrending"] = old["hfTrending"]
    if old.get("hfNew"):
        merged["hfNew"] = merge_board_snapshot(old["hfNew"], payload.get("hfNew") or {})
    if old.get("funding"):
        merged["funding"] = funding_history(old["funding"], payload.get("funding") or {})
    merged["market"] = {
        **(payload.get("market") or {}),
        "series": {**(old.get("market") or {}).get("series", {}), **(payload.get("market") or {}).get("series", {})},
        "intraday": {
            **(old.get("market") or {}).get("intraday", {}),
            **(payload.get("market") or {}).get("intraday", {}),
        },
    }
    if not (payload.get("funding") or {}).get("items") and (old.get("funding") or {}).get("items"):
        merged["funding"] = old["funding"]
    return merged


def _targets(settings: Settings) -> list[Path]:
    paths = [settings.data_dir / "board.json"]
    site = settings.site_dir
    paths.append(site / "data" / "board.json")
    if (site / "app" / "index.html").is_file() or (site / "app").is_dir():
        paths.append(site / "app" / "data" / "board.json")
    return paths


def refresh_into(settings: Settings, *, output: Path | None = None) -> dict[str, Any]:
    targets = [output] if output else _targets(settings)
    old = load_json(targets[0].read_text(encoding="utf-8"), None) if targets[0].is_file() else None
    if not isinstance(old, dict):
        old = None
    payload = keep_last_good(build_board(settings), old)
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    written = []
    for path in targets:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text + "\n", encoding="utf-8")
        written.append(str(path))
    return {
        "paths": written,
        "generatedAt": payload["generatedAt"],
        "benchmarkRows": sum(len(board.get("rows") or []) for board in payload.get("benchmarks") or []),
        "githubRows": sum(len(period.get("rows") or []) for period in (payload.get("github") or {}).get("periods") or []),
        "hfNewRows": sum(
            len(period.get("items") or [])
            for section in (payload.get("hfNew") or {}).get("periods") or []
            for period in section.get("periods") or []
        ),
        "fundingRows": len((payload.get("funding") or {}).get("items") or []),
        "marketSeries": len((payload.get("market") or {}).get("series") or {}),
    }


def load_board(settings: Settings) -> dict[str, Any] | None:
    for path in _targets(settings):
        if path.is_file():
            data = load_json(path.read_text(encoding="utf-8"), None)
            if isinstance(data, dict):
                return data
    return None
