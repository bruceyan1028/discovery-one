"""Static-site web service."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from .config import Settings, get_settings


def create_web_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    settings.ensure_dirs()
    app = FastAPI(title="Discovery Lite", docs_url=None, redoc_url=None, openapi_url=None)
    index = settings.site_dir / "index.html"

    @app.middleware("http")
    async def _revalidate_html(request: Request, call_next):
        # a rebuilt site/app swaps the hashed assets but keeps index.html's name:
        # make the shell revalidate so a refresh always picks the new bundle
        response = await call_next(request)
        if str(response.headers.get("content-type", "")).startswith("text/html"):
            response.headers["Cache-Control"] = "no-cache"
        return response

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/app")
    def app_index():
        return RedirectResponse(url="/app/", status_code=307)

    @app.get("/", response_model=None)
    def home():
        if index.is_file():
            return FileResponse(index)
        return HTMLResponse(
            "<!doctype html><meta charset=utf-8><title>Discovery Lite</title>"
            "<body style='font-family:system-ui;max-width:40rem;margin:4rem auto;line-height:1.6'>"
            "<h1>Discovery Lite</h1><p>站点还没有生成。先运行：</p>"
            "<pre>make seed\nmake run</pre><p>然后刷新本页。</p></body>",
            status_code=200,
        )

    app.mount("/", StaticFiles(directory=str(settings.site_dir), html=True), name="site")
    return app


def run_web(host: str = "127.0.0.1", port: int = 8000, *, settings: Settings | None = None) -> None:
    import uvicorn

    app = create_web_app(settings)
    uvicorn.run(app, host=host, port=port, log_level="info")
