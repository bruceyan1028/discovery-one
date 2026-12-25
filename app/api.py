"""REST API (FastAPI) plus the HTTP MCP endpoint."""

from __future__ import annotations

import gzip
import hashlib
import hmac
import json
import logging
import os
from contextlib import asynccontextmanager
from threading import Lock
from typing import Any

from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from . import __version__, local_agents, model_settings
from .assets import AssetError, get_image, get_logo
from .board_feed import BoardFeed, media_files
from .boards import BoardError, get_board
from .channels import recompute_channels
from .config import Settings, get_settings
from .db import Database, init_database
from .fetch import FetchError, validate_url
from .json_codec import from_json, to_json
from .mcp_server import handle_payload
from .onboarding import OnboardingError, ProbeError, probe, run_trial, save_candidate
from .onboarding.agent import record_probe
from .pipeline.seed import seed_if_empty
from .qa_agent import AskRequest, sse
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

    boards = BoardFeed(settings)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        with boards.running(settings.board_enabled and bool(os.getenv("MYSQL_HOST"))):
            yield

    app = FastAPI(
        lifespan=lifespan,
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
        if auto_admin and not request.url.path.startswith("/api/delivery") and _is_loopback(request.client.host if request.client else None):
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
    def health(request: Request) -> dict[str, Any]:
        config = model_settings.effective(settings)
        counts = {}
        for table in ("signals", "sources", "channels", "channel_entries", "briefs"):
            row = db.query_one(f"SELECT COUNT(*) AS n FROM {table}")
            counts[table] = int(row["n"]) if row else 0
        return {
            "status": "ok",
            "version": __version__,
            "demo_mode": settings.demo_mode,
            "db_backend": db.backend,
            "llm_enabled": config["enabled"],
            "llm_simulated": config["model"].split(",")[0].strip() == "local-simulation",
            "local_agents": list(local_agents.enabled(request)) if admin_token else [],
            "feishu_enabled": settings.feishu_enabled,
            "webhook_enabled": settings.webhook_enabled,
            "email_enabled": settings.email_enabled,
            "admin_enabled": bool(admin_token),
            "harness_enabled": bool(admin_token),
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

    @app.get("/api/delivery", dependencies=[Depends(require_admin)])
    def delivery_panel() -> dict[str, Any]:
        from .delivery import panel

        return {"channels": panel.panel_view(db)}

    @app.get("/api/delivery/logs", dependencies=[Depends(require_admin)])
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

    @app.post("/api/ai/ask-stream", dependencies=[Depends(require_admin)])
    def ask_stream(body: AskRequest) -> StreamingResponse:
        config = model_settings.effective(settings)
        if not config["enabled"]:
            raise HTTPException(status_code=503, detail="请先在设置中配置兼容 Chat Completions 的模型")
        return StreamingResponse(
            sse(db, settings, config, body),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )

    @app.get("/api/ai/models/{agent}", dependencies=[Depends(require_admin)])
    def local_models(agent: str, request: Request, response: Response):
        if agent not in ("codex", "claude") or not local_agents.direct(request):
            raise HTTPException(status_code=403, detail="仅允许本机同源直连")
        binary = local_agents.enabled(request).get(agent)
        if not binary:
            raise HTTPException(status_code=503, detail="请先启用本机助手")
        response.headers["Cache-Control"] = "no-store"
        return local_agents.discover(agent, binary)

    @app.post("/api/ai/agent-stream", dependencies=[Depends(require_admin)])
    def agent_stream(body: local_agents.AgentRequest, request: Request) -> StreamingResponse:
        if not local_agents.direct(request):
            raise HTTPException(status_code=403, detail="本机助手仅允许本机同源直连")
        binary = local_agents.enabled(request).get(body.agent)
        if not binary:
            raise HTTPException(status_code=503, detail="此助手未启用，或本机缺少受支持的 CLI 和隔离环境")
        if body.model or body.effort:
            choices = local_agents.discover(body.agent, binary)["models"]
            choice = next((row for row in choices if row["id"] == body.model), None)
            if not choice or (body.effort and body.effort not in choice["efforts"]):
                raise HTTPException(status_code=400, detail="请重新选择模型和推理强度")
        return StreamingResponse(
            local_agents.sse(db, settings, body, binary, origin=request.headers["origin"]),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )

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
        from .livefeed import daily_board as live_daily_board

        board = live_daily_board(date, settings=settings)
        return board if board is not None else {"live": False}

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

    @app.get("/data/stocks")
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

    # On split-host installations /api belongs to the account service. The
    # workbench serves its public board data beside the existing public feed.
    @app.get("/data/live-boards/{kind}.json")
    def live_board(kind: str, request: Request, background: BackgroundTasks) -> Response:
        try:
            data, etag, source = boards.read(kind)
        except BoardError as exc:
            raise HTTPException(status_code=404, detail="board unavailable") from exc
        if boards.needs_refresh(kind):
            background.add_task(boards.refresh, kind)
        headers = {"Cache-Control": "no-cache", "ETag": etag, "X-Board-Source": source}
        if request.headers.get("if-none-match") == etag:
            return Response(status_code=304, headers=headers)
        return Response(data, media_type="application/json", headers=headers)

    @app.get("/api/boards/{kind}")
    def board_payload(kind: str) -> dict[str, Any]:
        try:
            return get_board(kind, settings)
        except BoardError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/products")
    def product_board() -> dict[str, Any]:
        try:
            return get_board("software", settings)
        except BoardError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/hardware")
    def hardware_board() -> dict[str, Any]:
        try:
            return get_board("hardware", settings)
        except BoardError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    image_headers = {
        "Cache-Control": "public, max-age=604800, stale-while-revalidate=86400",
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox",
    }

    def cached_asset(payload: bytes, media_type: str) -> Response:
        digest = hashlib.sha256(payload).hexdigest()
        return Response(content=payload, media_type=media_type, headers={**image_headers, "ETag": f'"{digest}"'})

    @app.get("/app/data/boards/media/{name}")
    @app.get("/data/boards/media/{name}")
    def board_media(name: str) -> Response:
        asset = media_files().get(name) or boards.hardware.media.files.get(name)
        if not asset:
            raise HTTPException(status_code=404, detail="board asset unavailable")
        path, media_type = asset
        if isinstance(path, bytes):
            return cached_asset(path, media_type)
        # Pages downloads multiple galleries concurrently. Stream from the
        # allowlisted path so large product photos never accumulate in RAM.
        try:
            stat = path.stat()
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="board asset unavailable") from exc
        return FileResponse(path, media_type=media_type, headers=image_headers, stat_result=stat)

    @app.get("/api/assets/logo")
    def logo_asset(domain: str = Query(min_length=3, max_length=253)) -> Response:
        try:
            payload, media_type = get_logo(domain, settings)
        except AssetError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return cached_asset(payload, media_type)

    @app.get("/api/assets/image")
    @app.get("/api/product-media")
    def image_asset(url: str = Query(min_length=8, max_length=2000)) -> Response:
        try:
            payload, media_type = get_image(url, settings)
        except AssetError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return cached_asset(payload, media_type)

    # Compatibility endpoints for older static clients. They now derive from
    # the same real board payloads instead of returning synthetic samples.
    @app.get("/api/insights/models")
    def insights_models() -> dict[str, Any]:
        payload = get_board("dashboard", settings)
        models = (payload.get("leaderboard") or {}).get("models") or []
        return {"models": models}

    @app.get("/api/insights/repos")
    def insights_repos() -> dict[str, Any]:
        payload = get_board("industry", settings)
        periods = (payload.get("github") or {}).get("periods") or []
        repos = periods[0].get("rows", []) if periods else []
        return {"repos": repos}

    @app.get("/api/insights/funding")
    def insights_funding() -> dict[str, Any]:
        payload = get_board("industry", settings)
        return {"events": (payload.get("funding") or {}).get("items") or []}

    @app.get("/api/insights/products")
    def insights_products() -> dict[str, Any]:
        payload = get_board("software", settings)
        return {"products": payload.get("products") or []}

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

    from .livefeed import ChannelArchive

    channel_archive = ChannelArchive()
    live_cache: dict[str, dict[str, Any]] = {}
    snapshot_lock = Lock()

    @app.get("/data/discovery-one.json")
    @app.get("/app/data/discovery-one.json")
    def snapshot_data(request: Request, static: bool = False) -> Response:
        """The workbench snapshot, with the collection's newest records merged in.

        The baked file freezes at image build time; where the collection
        database is configured (dev), its recent records and the day's brief
        replace the stale feeds, so 平台聚合 and 日报 follow the collection.
        ``?static=1`` additionally bakes reader payloads and market series so
        the mirrored GitHub Pages site behaves like the app without its API.
        """
        import time

        from .livefeed import merge_snapshot

        key = "static" if static else "live"
        entry = live_cache.setdefault(key, {"at": 0.0, "payload": None})
        ttl = 300 if static else 120
        # Only one export should hold the card window and parsed source file.
        # Readers with cached cards can continue while a new export is built.
        if (not entry["payload"] or time.time() - entry["at"] > ttl) and snapshot_lock.acquire(
            blocking=not entry["payload"]
        ):
            try:
                if not entry["payload"] or time.time() - entry["at"] > ttl:
                    baked = settings.site_dir / "app" / "data" / "discovery-one.json"
                    try:
                        base = from_json(baked.read_bytes())
                    except (OSError, ValueError):
                        base = None
                    merged = merge_snapshot(base, static=static, settings=settings, archive=channel_archive)
                    del base
                    if merged is not None:
                        data = to_json(merged)
                        del merged
                        # Both the static and the live card cache keep full historical
                        # readers. Retain a single compressed copy, published atomically.
                        encoded = gzip.compress(data, compresslevel=1, mtime=0)
                        entry["payload"] = (encoded, hashlib.sha256(data).hexdigest())
                        del data
                    entry["at"] = time.time()
            finally:
                snapshot_lock.release()
        if payload := entry["payload"]:
            encoded, digest = payload
            accepts = request.headers.get("accept-encoding", "").lower().split(",")
            # Internal consumers call this function with their own request
            # and pass the body straight to a JSON decoder.
            compressed = request.method == "GET" and any(part.strip() == "gzip" for part in accepts)
            etag = f'"{digest}-gzip"' if compressed else f'"{digest}"'
            headers = {"Cache-Control": "public, no-cache", "ETag": etag, "Vary": "Accept-Encoding"}
            if request.method == "GET" and request.headers.get("if-none-match") == etag:
                return Response(status_code=304, headers=headers)
            if compressed:
                headers["Content-Encoding"] = "gzip"
            content = encoded if compressed else gzip.decompress(encoded)
            return Response(content=content, media_type="application/json", headers=headers)
        return serve_data("discovery-one")

    @app.get("/data/live-view/{record_id}")
    def live_view_data(record_id: str) -> Response:
        """A collected record's reader payload, built from its analysis and full text.

        The merged snapshot carries the live items as cards; the Reader asks
        for this the first time one is opened, so the snapshot itself stays
        small instead of packing every article's body into it.
        """
        from .livefeed import live_view

        view = live_view(record_id, settings=settings)
        if not view:
            raise HTTPException(status_code=404, detail="record not found")
        return Response(
            content=to_json({"id": record_id, "view": view}),
            media_type="application/json",
            headers={"Cache-Control": "private, max-age=300"},
        )

    @app.get("/data/board.json")
    @app.get("/app/data/board.json")
    @app.get("/api/industry-board")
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
