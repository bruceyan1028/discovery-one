"""REST API (FastAPI) plus the HTTP MCP endpoint."""

from __future__ import annotations

import hmac
import logging
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import __version__
from .channels import recompute_channels
from .config import Settings, get_settings
from .db import Database, init_database
from .fetch import FetchError, validate_url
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


def _ensure_memberships(db: Database, settings: Settings) -> None:
    signals = db.query_one("SELECT COUNT(*) AS n FROM signals")
    entries = db.query_one("SELECT COUNT(*) AS n FROM channel_entries")
    if signals and int(signals["n"]) > 0 and (not entries or int(entries["n"]) == 0):
        recompute_channels(db)


def create_app(settings: Settings | None = None, database: Database | None = None) -> FastAPI:
    settings = settings or get_settings()
    settings.ensure_dirs()
    db = database or init_database(settings)
    if database is None and settings.demo_mode:
        if seed_if_empty(db, settings):
            recompute_channels(db)
        else:
            _ensure_memberships(db, settings)

    app = FastAPI(
        title="Discovery Lite API",
        version=__version__,
        description=(
            "Read-only signal API with structured filters (channel, region, content type, "
            "topic, entity, time). Titles, summaries and links only. "
            "Write endpoints for source onboarding require ADMIN_TOKEN."
        ),
    )
    app.state.db = db
    app.state.settings = settings

    def require_admin(authorization: str | None = Header(default=None)) -> None:
        token = settings.admin_token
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
            "llm_enabled": settings.llm_enabled,
            "feishu_enabled": settings.feishu_enabled,
            "webhook_enabled": settings.webhook_enabled,
            "email_enabled": settings.email_enabled,
            "admin_enabled": bool(settings.admin_token),
            "counts": counts,
        }

    @app.get("/api/taxonomy")
    def taxonomy() -> dict[str, Any]:
        return taxonomy_summary(load_taxonomy())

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

    @app.get("/api/stats")
    def aggregated(group_by: str = "channel") -> dict[str, Any]:
        try:
            return stats(db, group_by=group_by)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/sources")
    def sources() -> dict[str, Any]:
        return {"sources": list_sources(db)}

    @app.get("/api/briefs")
    def briefs(kind: str | None = None, limit: int = Query(default=20, ge=1, le=100)) -> dict[str, Any]:
        return {"briefs": list_briefs(db, kind, limit)}

    @app.get("/api/briefs/latest")
    def brief_latest(kind: str = "daily") -> dict[str, Any]:
        row = latest_brief(db, kind)
        if not row:
            raise HTTPException(status_code=404, detail=f"no {kind} brief yet")
        return row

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

    return app


def run_api(host: str = "127.0.0.1", port: int = 8080, *, settings: Settings | None = None) -> None:
    import uvicorn

    app = create_app(settings)
    uvicorn.run(app, host=host, port=port, log_level="info")


def validate_for_api(url: str, settings: Settings) -> None:
    """Exposed for tests: the same SSRF gate the onboarding endpoints use."""
    validate_url(url, allowed_ports=settings.fetch_allowed_ports)
