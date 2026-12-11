"""REST API (FastAPI) plus the HTTP MCP endpoint."""

from __future__ import annotations

import hmac
import json
import logging
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import __version__, model_settings
from .channels import recompute_channels
from .config import Settings, get_settings
from .covers import image_url
from .db import Database, init_database
from .fetch import FetchError, validate_url
from .insights import (
    get_funding_events,
    get_hot_products,
    get_model_leaderboard,
    get_trending_repos,
)
from .mcp_server import handle_payload
from .onboarding import OnboardingError, ProbeError, probe, run_trial, save_candidate
from .onboarding.agent import record_probe
from .pipeline.seed import seed_if_empty
from .query import (
    get_channel,
    get_signal,
    latest_brief,
    list_briefs,
    list_channels,
    list_sources,
    search_signals,
    stats,
)
from .taxonomy import load_taxonomy, taxonomy_summary

log = logging.getLogger("api")


class ProbeRequest(BaseModel):
    url: str = Field(min_length=1, max_length=2000)


class TrialRequest(BaseModel):
    candidate: dict[str, Any]


class SaveRequest(BaseModel):
    candidate: dict[str, Any]
    name: str | None = None
    tier: str = "community"
    confirm_license: bool = False
    enabled: bool = False


class ModelSettingsBody(BaseModel):
    provider: str = ""
    base_url: str = ""
    model: str = ""
    # omitted keeps the stored key (so the page can edit the rest without it)
    api_key: str | None = None


class EnabledBody(BaseModel):
    enabled: bool


class PlatformBody(BaseModel):
    # one of the snapshot's platform groups, or null/"" to go back to the automatic guess
    platform: str | None = None


class SourcesBulkBody(BaseModel):
    enabled: bool
    source_ids: list[str] = Field(default_factory=list)
    platform: str | None = None


class DependenciesBody(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)


class DeliveryConfigBody(BaseModel):
    enabled: bool | None = None
    # secret fields left empty keep the stored value
    config: dict[str, Any] = Field(default_factory=dict)


def _ensure_memberships(db: Database, settings: Settings) -> None:
    signals = db.query_one("SELECT COUNT(*) AS n FROM signals")
    entries = db.query_one("SELECT COUNT(*) AS n FROM channel_entries")
    if signals and int(signals["n"]) > 0 and (not entries or int(entries["n"]) == 0):
        recompute_channels(db)


def _is_loopback(host: str | None) -> bool:
    if not host:
        return False
    return host in {"127.0.0.1", "::1", "localhost"} or host.startswith("::ffff:127.")


def create_app(settings: Settings | None = None, database: Database | None = None) -> FastAPI:
    settings = settings or get_settings()
    settings.ensure_dirs()
    admin_token = settings.admin_token
    auto_admin = False
    if settings.auto_admin_token and settings.demo_mode and not admin_token:
        from .admin_token import load_or_create

        admin_token = load_or_create(settings)
        auto_admin = bool(admin_token)
    db = database or init_database(settings)
    if database is None and settings.demo_mode:
        if seed_if_empty(db, settings):
            recompute_channels(db)
        else:
            _ensure_memberships(db, settings)

    app = FastAPI(
        title="Discovery One API",
        version=__version__,
        description=(
            "Read-only signal API with structured filters (channel, region, content type, "
            "topic, entity, time). Titles, summaries and links only. "
            "Write endpoints for source onboarding require ADMIN_TOKEN."
        ),
    )
    app.state.db = db
    app.state.settings = settings

    @app.middleware("http")
    async def _revalidate_html(request: Request, call_next):
        # the workbench shell must never be served from a stale browser cache:
        # a rebuilt site/app changes the asset hashes, but index.html keeps its name
        response = await call_next(request)
        if str(response.headers.get("content-type", "")).startswith("text/html"):
            response.headers["Cache-Control"] = "no-cache"
        return response

    def require_admin(request: Request, authorization: str | None = Header(default=None)) -> None:
        # a local demo install is single-user: writes from the loopback interface
        # skip the token (the token still guards docker/LAN and real deployments)
        if auto_admin and _is_loopback(request.client.host if request.client else None):
            return
        token = admin_token
        if not token:
            raise HTTPException(
                status_code=403,
                detail="admin endpoints are disabled: set ADMIN_TOKEN in .env to enable source onboarding",
            )
        if not authorization or not authorization.lower().startswith("bearer "):
            raise HTTPException(status_code=401, detail="missing bearer token")
        supplied = authorization.split(" ", 1)[1].strip()
        if not hmac.compare_digest(supplied, token):
            raise HTTPException(status_code=401, detail="invalid admin token")

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        counts = {}
        for table in ("signals", "sources", "channels", "channel_entries", "briefs"):
            row = db.query_one(f"SELECT COUNT(*) AS n FROM {table}")
            counts[table] = int(row["n"]) if row else 0
        return {
            "status": "ok",
            "version": __version__,
            "demo_mode": settings.demo_mode,
            "db_backend": db.backend,
            "llm_enabled": model_settings.effective(settings)["enabled"],
            "feishu_enabled": settings.feishu_enabled,
            "webhook_enabled": settings.webhook_enabled,
            "email_enabled": settings.email_enabled,
            "admin_enabled": bool(admin_token),
            "counts": counts,
        }

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    def readyz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/site-manifest")
    def site_manifest() -> dict[str, list[str]]:
        """List the built workbench files so mirrors can copy the site exactly."""
        files: list[str] = []
        app_dir = settings.site_dir / "app"
        if app_dir.is_dir():
            for path in sorted(app_dir.rglob("*")):
                if path.is_file():
                    files.append(path.relative_to(app_dir).as_posix())
        return {"files": files}

    @app.get("/api/taxonomy")
    def taxonomy() -> dict[str, Any]:
        return taxonomy_summary(load_taxonomy())

    @app.get("/api/subscriptions")
    def subscriptions_state() -> dict[str, Any]:
        from . import subscriptions

        return subscriptions.state(db)

    @app.get("/api/skill/manifest")
    def skill_manifest_view() -> dict[str, Any]:
        from .snapshot import skill_manifest

        return skill_manifest()

    @app.post("/api/sources/bulk", dependencies=[Depends(require_admin)])
    def sources_bulk(body: SourcesBulkBody) -> dict[str, Any]:
        from . import subscriptions

        try:
            return subscriptions.set_sources(
                db, body.enabled, source_ids=body.source_ids or None, platform=body.platform
            )
        except subscriptions.SubscriptionError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/sources/{source_id}/toggle", dependencies=[Depends(require_admin)])
    def source_toggle(source_id: str, body: EnabledBody) -> dict[str, Any]:
        from . import subscriptions

        try:
            return subscriptions.set_source(db, source_id, body.enabled)
        except subscriptions.SubscriptionError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/sources/{source_id}/platform", dependencies=[Depends(require_admin)])
    def source_platform(source_id: str, body: PlatformBody) -> dict[str, Any]:
        from . import subscriptions

        try:
            return subscriptions.set_platform(db, source_id, body.platform)
        except subscriptions.SubscriptionError as exc:
            row = db.query_one("SELECT source_id FROM sources WHERE source_id=?", (source_id,))
            raise HTTPException(status_code=400 if row else 404, detail=str(exc)) from exc

    @app.post("/api/channels/{channel_id}/subscribe", dependencies=[Depends(require_admin)])
    def channel_subscribe(channel_id: str, body: EnabledBody) -> dict[str, Any]:
        from . import subscriptions

        try:
            return subscriptions.set_channel(db, channel_id, body.enabled)
        except subscriptions.SubscriptionError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/delivery")
    def delivery_panel() -> dict[str, Any]:
        from .delivery import panel

        return {"channels": panel.panel_view(db)}

    @app.get("/api/delivery/logs")
    def delivery_logs(limit: int = Query(default=30, ge=1, le=200)) -> dict[str, Any]:
        from .delivery import panel

        return {"logs": panel.logs(db, limit)}

    @app.post("/api/delivery/push", dependencies=[Depends(require_admin)])
    def delivery_push() -> dict[str, Any]:
        from .delivery import panel

        return {"results": panel.push_enabled(db, settings)}

    @app.post("/api/delivery/{channel}/config", dependencies=[Depends(require_admin)])
    def delivery_save(channel: str, body: DeliveryConfigBody) -> dict[str, Any]:
        from .delivery import panel
        from .delivery.errors import DeliveryError

        try:
            panel.save_config(db, channel, body.enabled, body.config)
        except DeliveryError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"channels": panel.panel_view(db)}

    @app.post("/api/delivery/{channel}/test", dependencies=[Depends(require_admin)])
    def delivery_test(channel: str) -> dict[str, Any]:
        from .delivery import panel
        from .delivery.errors import DeliveryError

        try:
            return panel.send(db, settings, channel, "test")
        except DeliveryError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/settings/dependencies")
    def dependencies_view() -> dict[str, Any]:
        from . import dependencies

        return dependencies.masked(settings)

    @app.post("/api/settings/dependencies", dependencies=[Depends(require_admin)])
    def dependencies_save(body: DependenciesBody) -> dict[str, Any]:
        from . import dependencies
        from .config import reset_settings_cache

        dependencies.save(settings, body.values)
        reset_settings_cache()
        return dependencies.masked(settings)

    @app.get("/api/settings/model")
    def model_settings_view() -> dict[str, Any]:
        return model_settings.masked(settings)

    @app.post("/api/settings/model", dependencies=[Depends(require_admin)])
    def model_settings_save(body: ModelSettingsBody) -> dict[str, Any]:
        current = model_settings.load(settings)
        key = body.api_key if body.api_key is not None else current.get("api_key", "")
        model_settings.save(
            settings,
            {
                "provider": body.provider,
                "base_url": body.base_url,
                "model": body.model,
                "api_key": key,
            },
        )
        return model_settings.masked(settings)

    @app.post("/api/settings/model/test", dependencies=[Depends(require_admin)])
    def model_settings_test() -> dict[str, Any]:
        from . import llm

        eff = model_settings.effective(settings)
        if not eff["enabled"]:
            raise HTTPException(status_code=400, detail="no model configured")
        parsed = llm.complete_json(
            [
                {"role": "system", "content": 'Reply with JSON {"ok": true}.'},
                {"role": "user", "content": "ping"},
            ],
            settings,
            temperature=0,
            max_tokens=64,
            timeout=30,
        )
        if parsed is None:
            raise HTTPException(status_code=502, detail="model endpoint did not answer")
        return {"ok": True, "model": eff["model"]}

    @app.get("/api/channels")
    def channels() -> dict[str, Any]:
        return {"channels": list_channels(db)}

    @app.get("/api/channels/{channel_id}")
    def channel_detail(
        channel_id: str,
        limit: int = Query(default=40, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
    ) -> dict[str, Any]:
        result = get_channel(db, channel_id, settings=settings, limit=limit, offset=offset)
        if not result:
            raise HTTPException(status_code=404, detail="channel not found")
        return result

    @app.get("/api/signals")
    def signals(
        channel: str | None = None,
        region: str | None = None,
        content_type: str | None = None,
        topic: str | None = None,
        entity: str | None = None,
        q: str | None = None,
        since: str | None = None,
        until: str | None = None,
        limit: int = Query(default=40, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        compact: bool = False,
    ) -> dict[str, Any]:
        return search_signals(
            db,
            settings=settings,
            channel=channel,
            region=region,
            content_type=content_type,
            topic=topic,
            entity=entity,
            query=q,
            since=since,
            until=until,
            limit=limit,
            offset=offset,
            compact=compact,
        )

    @app.get("/api/signals/{signal_id}")
    def signal_detail(signal_id: str) -> dict[str, Any]:
        result = get_signal(db, signal_id, settings=settings)
        if not result:
            raise HTTPException(status_code=404, detail="signal not found")
        return result

    @app.get("/api/signals/{signal_id}/view")
    def signal_view(signal_id: str) -> dict[str, Any]:
        from .reader.view import ensure_view

        view = ensure_view(db, settings, signal_id)
        if not view:
            raise HTTPException(status_code=404, detail="signal not found")
        return {"signal_id": signal_id, "view": view}

    @app.get("/api/pipeline/live")
    def pipeline_live() -> dict[str, Any]:
        """Live collection figures read from the environment's MySQL database.

        In dev the production collectors write ``ai_signal_dev`` while the
        workbench serves a baked snapshot; this lets the sidebar's pipeline
        card follow a running job between snapshot rebuilds. Environments
        without ``MYSQL_*`` (or without a collection database) answer
        ``live: false`` and the workbench keeps the snapshot figures.
        """
        import os

        host = os.environ.get("MYSQL_HOST")
        if not host:
            return {"live": False}

        import pymysql

        try:
            conn = pymysql.connect(
                host=host,
                port=int(os.environ.get("MYSQL_PORT") or 3306),
                user=os.environ.get("MYSQL_USER") or "",
                password=os.environ.get("MYSQL_PASSWORD") or "",
                database=os.environ.get("MYSQL_DATABASE") or "",
                cursorclass=pymysql.cursors.DictCursor,
                connect_timeout=3,
                read_timeout=5,
            )
        except Exception as exc:  # noqa: BLE001 - the card must not break the page
            return {"live": False, "error": f"{type(exc).__name__}"}

        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT COUNT(*) AS n, MAX(created_at) AS last, "
                    "COALESCE(SUM(created_at >= CURDATE()), 0) AS today FROM signals"
                )
                sig = cur.fetchone() or {}
                cur.execute("SELECT COUNT(*) AS n FROM sources")
                src = cur.fetchone() or {}
                cur.execute(
                    "SELECT job, period, status, stage, started_at, finished_at, updated_at "
                    "FROM job_runs ORDER BY updated_at DESC LIMIT 3"
                )
                jobs = []
                for row in cur.fetchall():
                    jobs.append(
                        {
                            key: value.isoformat() if hasattr(value, "isoformat") else value
                            for key, value in row.items()
                        }
                    )
        except Exception as exc:  # noqa: BLE001 - same: degrade to snapshot figures
            return {"live": False, "error": f"{type(exc).__name__}"}
        finally:
            conn.close()

        last = sig.get("last")
        return {
            "live": True,
            "signals": int(sig.get("n") or 0),
            "signals_today": int(sig.get("today") or 0),
            "sources": int(src.get("n") or 0),
            "last_write": last.isoformat() if hasattr(last, "isoformat") else last,
            "running": any(str(job.get("status")) == "running" for job in jobs),
            "jobs": jobs,
        }

    @app.get("/api/board")
    def daily_board(date: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")) -> dict[str, Any]:
        """The 日报 board computed from the collection database.

        The baked snapshot's daily board freezes at image build time; in dev the
        collector keeps writing analyzed items into MySQL's 条目表, so the board
        (热点/词云/评分榜) is computed here from a day's collected items. The day
        defaults to the newest one with items. Answers ``live: false`` wherever
        no collection database is configured.
        """
        import json as _json
        import os
        from collections import Counter
        from datetime import date as _date
        from datetime import datetime as _datetime
        from datetime import timedelta

        host = os.environ.get("MYSQL_HOST")
        if not host:
            return {"live": False}

        import pymysql

        try:
            conn = pymysql.connect(
                host=host,
                port=int(os.environ.get("MYSQL_PORT") or 3306),
                user=os.environ.get("MYSQL_USER") or "",
                password=os.environ.get("MYSQL_PASSWORD") or "",
                database=os.environ.get("MYSQL_DATABASE") or "",
                cursorclass=pymysql.cursors.DictCursor,
                connect_timeout=3,
                read_timeout=15,
            )
        except Exception as exc:  # noqa: BLE001 - the page must not break on this
            return {"live": False, "error": type(exc).__name__}

        def jp(path: str, *, unquote: bool = True) -> str:
            """A JSON path with a quoted key: '$."质量分"' (Chinese keys need quotes)."""
            return f"JSON_UNQUOTE(JSON_EXTRACT(CAST(fields AS JSON), '{path}'))" if unquote else (
                f"JSON_EXTRACT(CAST(fields AS JSON), '{path}')"
            )

        def key(name: str) -> str:
            return jp(f'$."{name}"')

        # a story's picture, under whichever name the collectors store it; a missing key is NULL
        cover_paths = [
            path
            for name in ("图片链接", "封面", "封面图", "图片", "头图", "cover", "image", "媒体资源")
            for path in (f'$."{name}"', f'$."{name}"."link"', f'$."{name}"."url"')
        ]
        cover_paths.append('$."媒体资源"."images"[0]."url"')
        # JSON_ARRAY keeps every candidate, so a junk first match cannot hide a real picture behind it
        cover_expr = "JSON_ARRAY(" + ", ".join(jp(path) for path in cover_paths) + ")"

        cols = ", ".join(
            [
                "record_id",
                f"{key('质量分')} AS q",
                f"{key('中文标题')} AS cn",
                f"{key('标题')} AS title",
                f"{key('为何重要')} AS why",
                f"{key('中文摘要')} AS summary",
                f"{key('来源')} AS source",
                f"{key('分类')} AS category",
                f"{jp('$.\"主题\"', unquote=False)} AS topics",
                f"{jp('$.\"链接\".\"link\"')} AS url",
                f"{cover_expr} AS covers",
            ]
        )

        def terms_of(rows: list[dict[str, Any]]) -> Counter:
            counter: Counter = Counter()
            for row in rows:
                label = str(row.get("category") or "").strip()
                if label and label != "其他":
                    counter[label] += 1
                raw = row.get("topics")
                try:
                    tags = raw if isinstance(raw, list) else _json.loads(raw or "[]")
                except (TypeError, ValueError):
                    tags = []
                for tag in tags or []:
                    if isinstance(tag, str) and tag and tag != "其他":
                        counter[tag] += 1
            return counter

        try:
            with conn.cursor() as cur:
                if date:
                    day = _date.fromisoformat(date)
                else:
                    cur.execute("SELECT MAX(updated_at) AS m FROM records WHERE table_key='条目表'")
                    latest = (cur.fetchone() or {}).get("m")
                    if latest is None:
                        return {"live": True, "date": _date.today().isoformat(), "count": 0,
                                "hot": [], "keywords": [], "top": []}
                    day = latest.date() if isinstance(latest, _datetime) else _date.fromisoformat(str(latest)[:10])
                start = _datetime.combine(day, _datetime.min.time())
                end = start + timedelta(days=1)
                cur.execute(
                    f"SELECT {cols} FROM records WHERE table_key='条目表' "
                    "AND updated_at >= %s AND updated_at < %s LIMIT 5000",
                    (start, end),
                )
                rows = cur.fetchall()
                cur.execute(
                    f"SELECT {key('分类')} AS category, {jp('$.\"主题\"', unquote=False)} AS topics "
                    "FROM records WHERE table_key='条目表' "
                    "AND updated_at >= %s AND updated_at < %s LIMIT 5000",
                    (start - timedelta(days=1), start),
                )
                prev_rows = cur.fetchall()
        except Exception as exc:  # noqa: BLE001 - same: the snapshot board stands
            return {"live": False, "error": type(exc).__name__}
        finally:
            conn.close()

        items: list[dict[str, Any]] = []
        for row in rows:
            title = str(row.get("title") or "").strip()
            if not title:
                continue
            try:
                score = float(row.get("q") or 0)
            except (TypeError, ValueError):
                score = 0.0
            why = str(row.get("why") or "").strip() or str(row.get("summary") or "").strip()
            if why.startswith("背景："):
                why = why[len("背景："):]
            cover = ""
            raw_covers = row.get("covers")
            try:
                candidates = _json.loads(raw_covers) if isinstance(raw_covers, str) else raw_covers
            except (TypeError, ValueError):
                candidates = []
            for candidate in candidates if isinstance(candidates, list) else []:
                cover = image_url(candidate) or ""
                if cover:
                    break
            items.append(
                {
                    "id": str(row.get("record_id") or ""),
                    "title": title,
                    "cn": str(row.get("cn") or "").strip(),
                    "why": why[:120],
                    "score": score,
                    "source": str(row.get("source") or ""),
                    "url": str(row.get("url") or ""),
                    "cover": cover,
                }
            )
        items.sort(key=lambda it: it["score"], reverse=True)
        scored = [it for it in items if it["score"] > 0]

        hot = [
            {"id": it["id"], "title": it["title"], "cn": it["cn"], "heat": round(it["score"])}
            for it in scored[:5]
        ]
        top = [
            {
                "id": it["id"],
                "title": it["title"],
                "cn": it["cn"],
                "why": it["why"],
                "score": round(it["score"]),
                "source": it["source"],
                "url": it["url"],
                "cover": it["cover"],
            }
            for it in scored[:8]
        ]

        counts = terms_of(rows)
        before = terms_of(prev_rows)
        peak = max(counts.values()) if counts else 1
        keywords = [
            {"term": term, "heat": round(100 * n / peak), "delta": n - before.get(term, 0)}
            for term, n in counts.most_common(18)
        ]

        return {
            "live": True,
            "date": day.isoformat(),
            "count": len(items),
            "hot": hot,
            "keywords": keywords,
            "top": top,
        }

    @app.get("/api/stats")
    def aggregated(group_by: str = "channel") -> dict[str, Any]:
        try:
            return stats(db, group_by=group_by)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/sources")
    def sources() -> dict[str, Any]:
        from .snapshot import _platform

        items = []
        for source in list_sources(db):
            config = source.get("config") or {}
            override = str(config.get("platform") or "").strip()
            unpinned = {**source, "config": {k: v for k, v in config.items() if k != "platform"}}
            items.append(
                {
                    **source,
                    "platform": _platform(source),
                    "platform_auto": _platform(unpinned),
                    "platform_override": override or None,
                }
            )
        return {"sources": items}

    @app.get("/api/briefs")
    def briefs(kind: str | None = None, limit: int = Query(default=20, ge=1, le=100)) -> dict[str, Any]:
        return {"briefs": list_briefs(db, kind, limit)}

    @app.get("/api/briefs/latest")
    def brief_latest(kind: str = "daily") -> dict[str, Any]:
        row = latest_brief(db, kind)
        if not row:
            raise HTTPException(status_code=404, detail=f"no {kind} brief yet")
        return row

    @app.get("/api/daily")
    def daily_latest() -> dict[str, Any]:
        row = db.query_one(
            "SELECT day, payload FROM briefs WHERE kind='daily' AND payload IS NOT NULL "
            "ORDER BY day DESC LIMIT 1"
        )
        if not row:
            raise HTTPException(status_code=404, detail="no daily payload yet")
        return json.loads(row["payload"])

    @app.get("/api/daily/{day}")
    def daily_by_day(day: str) -> dict[str, Any]:
        row = db.query_one(
            "SELECT day, payload FROM briefs WHERE kind='daily' AND day=?",
            (day,),
        )
        if not row or not row.get("payload"):
            raise HTTPException(status_code=404, detail=f"no daily payload for {day}")
        return json.loads(row["payload"])

    @app.get("/api/stocks")
    def stocks(market: str = Query(default="us", pattern="^(us|cn|hk)$")) -> dict[str, Any]:
        from .stocks import market_quotes

        try:
            return market_quotes(market)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/audio")
    def audio(url: str = Query(min_length=8, max_length=2000)) -> dict[str, Any]:
        from .audio import resolve

        return resolve(url, settings)

    @app.get("/api/insights/models")
    def insights_models() -> dict[str, Any]:
        return {"models": get_model_leaderboard()}

    @app.get("/api/insights/repos")
    def insights_repos() -> dict[str, Any]:
        return {"repos": get_trending_repos()}

    @app.get("/api/insights/funding")
    def insights_funding() -> dict[str, Any]:
        return {"events": get_funding_events()}

    @app.get("/api/insights/products")
    def insights_products() -> dict[str, Any]:
        return {"products": get_hot_products()}

    @app.post("/api/onboarding/probe", dependencies=[Depends(require_admin)])
    def onboarding_probe(body: ProbeRequest) -> dict[str, Any]:
        try:
            result = probe(body.url, settings)
        except (ProbeError, FetchError) as exc:
            code = getattr(exc, "code", "probe_failed")
            record_probe(db, body.url, {"error": code, "message": str(exc)}, status="error")
            raise HTTPException(status_code=400, detail={"error": code, "message": str(exc)}) from exc
        except Exception as exc:
            log.exception("probe failed unexpectedly")
            record_probe(db, body.url, {"error": "probe_failed", "message": str(exc)}, status="error")
            raise HTTPException(
                status_code=500,
                detail={"error": "probe_failed", "message": f"{type(exc).__name__}: {exc}"[:300]},
            ) from exc
        record_probe(db, body.url, result)
        return result

    @app.post("/api/onboarding/trial", dependencies=[Depends(require_admin)])
    def onboarding_trial(body: TrialRequest) -> dict[str, Any]:
        try:
            return run_trial(body.candidate, settings)
        except OnboardingError as exc:
            raise HTTPException(status_code=400, detail={"error": exc.code, "message": str(exc)}) from exc

    @app.post("/api/onboarding/sources", dependencies=[Depends(require_admin)])
    def onboarding_save(body: SaveRequest) -> dict[str, Any]:
        try:
            return save_candidate(
                db,
                body.candidate,
                settings,
                name=body.name,
                tier=body.tier,
                confirm_license=body.confirm_license,
                enabled=body.enabled,
            )
        except (OnboardingError, FetchError) as exc:
            code = getattr(exc, "code", "save_failed")
            raise HTTPException(status_code=400, detail={"error": code, "message": str(exc)}) from exc

    @app.post("/mcp")
    async def mcp(request: Request) -> Response:
        try:
            payload = await request.json()
        except ValueError:
            return JSONResponse(
                {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}},
                status_code=400,
            )
        result = handle_payload(payload, db, settings)
        if result is None:
            return Response(status_code=202)
        return JSONResponse(result)

    # Serve the built workbench from the same origin as /api, so its write
    # endpoints work without a proxy (the site dir only hosts the workbench).
    data_cache: dict[str, dict[str, Any]] = {}

    def serve_data(name: str) -> Response:
        """A published data document; a daily upstream wins over the baked file.

        The daily collector (GitHub Pages) publishes the newest snapshot and
        board there, so content updates need no image rebuild.
        """
        import time
        import urllib.error
        import urllib.request

        cached = data_cache.setdefault(name, {"at": 0.0, "data": b""})
        upstream = settings.snapshot_upstream
        if upstream and (time.time() - float(cached["at"]) > 600 or not cached["data"]):
            try:
                request = urllib.request.Request(
                    f"{upstream.rstrip('/')}/data/{name}.json",
                    headers={"User-Agent": settings.fetch_user_agent, "Cache-Control": "no-cache"},
                )
                with urllib.request.urlopen(request, timeout=15) as response:
                    payload = response.read()
                if payload:
                    cached["at"] = time.time()
                    cached["data"] = payload
            except (urllib.error.URLError, TimeoutError, OSError, ValueError):
                pass
        if cached["data"]:
            return Response(
                content=cached["data"],
                media_type="application/json",
                headers={"Cache-Control": "public, max-age=300"},
            )
        baked = settings.site_dir / "app" / "data" / f"{name}.json"
        if baked.is_file():
            return Response(
                content=baked.read_bytes(),
                media_type="application/json",
                headers={"Cache-Control": "public, max-age=300"},
            )
        raise HTTPException(status_code=404, detail=f"{name} not found")

    @app.get("/data/discovery-one.json")
    @app.get("/app/data/discovery-one.json")
    def snapshot_data() -> Response:
        return serve_data("discovery-one")

    @app.get("/data/board.json")
    @app.get("/app/data/board.json")
    @app.get("/api/board")
    def board_data() -> Response:
        return serve_data("board")

    index = settings.site_dir / "app" / "index.html"
    if index.is_file():
        from fastapi.staticfiles import StaticFiles

        @app.get("/")
        def root_index():
            from fastapi.responses import RedirectResponse

            return RedirectResponse(url="/app/", status_code=307)

        @app.get("/app")
        def app_index():
            from fastapi.responses import RedirectResponse

            return RedirectResponse(url="/app/", status_code=307)

        app.mount("/", StaticFiles(directory=str(settings.site_dir), html=True), name="site")

    return app


def run_api(host: str = "127.0.0.1", port: int = 8080, *, settings: Settings | None = None, worker: bool = False) -> None:
    import os
    import threading

    import uvicorn

    settings = settings or get_settings()
    app = create_app(settings)
    in_process = worker or os.environ.get("WORKER_IN_PROCESS", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    if in_process:
        from .worker import run_loop

        threading.Thread(
            target=run_loop,
            args=(settings,),
            name="pipeline-worker",
            daemon=True,
        ).start()

    uvicorn.run(app, host=host, port=port, log_level="info")


def validate_for_api(url: str, settings: Settings) -> None:
    """Exposed for tests: the same SSRF gate the onboarding endpoints use."""
    validate_url(url, allowed_ports=settings.fetch_allowed_ports)
