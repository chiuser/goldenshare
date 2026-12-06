from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.cors import CORSMiddleware

from src.app.api.router import router as api_router
from src.app.exceptions import install_exception_handlers
from src.app.runtime.announcement_archive_lifespan import install_data_center
from src.app.runtime.data_audit import install_data_audit
from src.app.dependencies.stock_daily_technical_indicators import install_stock_daily_technical_indicators
from src.foundation.config.settings import get_settings
from src.foundation.config.announcement_archive import announcements_enabled
from src.foundation.config.data_audit import data_audit_enabled
from src.foundation.config.etf_activity import etf_activity_enabled
from src.foundation.config.market_margin import market_margin_enabled
from src.foundation.config.weekly_review import weekly_review_enabled
from src.app.web.lifespan import web_lifespan
from src.app.web.middleware import AccessLogMiddleware, RequestIdMiddleware
from src.app.web.settings import FRONTEND_DIST_DIR, STATIC_DIR, WEALTH_DIST_DIR, get_web_settings


settings = get_web_settings()
FRONTEND_INDEX_FILE = FRONTEND_DIST_DIR / "index.html"
FRONTEND_ASSETS_DIR = FRONTEND_DIST_DIR / "assets"
FRONTEND_BRAND_DIR = FRONTEND_DIST_DIR / "brand"
WEALTH_INDEX_FILE = WEALTH_DIST_DIR / "index.html"
WEALTH_ASSETS_DIR = WEALTH_DIST_DIR / "assets"

app = FastAPI(
    title="Goldenshare Web",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    lifespan=web_lifespan,
)
app.add_middleware(RequestIdMiddleware)
app.add_middleware(AccessLogMiddleware)
if settings.web_cors_origins.strip():
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[origin.strip() for origin in settings.web_cors_origins.split(",") if origin.strip()],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="web-static")
if FRONTEND_ASSETS_DIR.exists():
    app.mount("/app/assets", StaticFiles(directory=str(FRONTEND_ASSETS_DIR)), name="frontend-assets")
if FRONTEND_BRAND_DIR.exists():
    app.mount("/app/brand", StaticFiles(directory=str(FRONTEND_BRAND_DIR)), name="frontend-brand")
if WEALTH_ASSETS_DIR.exists():
    app.mount("/wealth/assets", StaticFiles(directory=str(WEALTH_ASSETS_DIR)), name="wealth-assets")
install_exception_handlers(app)
install_data_center(app)
install_stock_daily_technical_indicators(app)
app.include_router(api_router)
install_data_audit(app, get_settings())

_default_openapi = app.openapi


def _openapi():
    if app.openapi_schema is None:
        from src.biz.api.wealth.market.index_detail_debug import add_openapi_responses

        add_openapi_responses(_default_openapi())
    return app.openapi_schema


app.openapi = _openapi


def _build_frontend_dev_url(path: str = "") -> str:
    base = settings.frontend_dev_server_url.strip().rstrip("/")
    suffix = f"/{path.lstrip('/')}" if path else ""
    return f"{base}/app{suffix}"


def _frontend_app_response(path: str = ""):  # type: ignore[no-untyped-def]
    if settings.frontend_dev_server_url.strip():
        return RedirectResponse(url=_build_frontend_dev_url(path))
    if FRONTEND_INDEX_FILE.exists():
        return FileResponse(FRONTEND_INDEX_FILE)
    return PlainTextResponse(
        "Frontend app is not built yet. Run `cd frontend && npm install && npm run build` "
        "or configure FRONTEND_DEV_SERVER_URL for local development.",
        status_code=503,
    )


def _wealth_app_response():  # type: ignore[no-untyped-def]
    if WEALTH_INDEX_FILE.exists():
        return FileResponse(WEALTH_INDEX_FILE)
    return PlainTextResponse(
        "Wealth app is not built yet. Run `cd wealth && npm install && npm run build`.",
        status_code=503,
    )


@app.get("/", include_in_schema=False)
def root():  # type: ignore[no-untyped-def]
    return RedirectResponse(url="/wealth/login")


@app.get("/wealth/favicon-wealth.png", include_in_schema=False)
def wealth_favicon():  # type: ignore[no-untyped-def]
    favicon_file = WEALTH_DIST_DIR / "favicon-wealth.png"
    if favicon_file.exists():
        return FileResponse(favicon_file)
    return PlainTextResponse("Wealth favicon is not built yet.", status_code=503)


@app.get("/wealth", include_in_schema=False)
def wealth_app_root():  # type: ignore[no-untyped-def]
    return RedirectResponse(url="/wealth/login")


@app.get("/wealth/{subpath:path}", include_in_schema=False)
def wealth_app_subpath(subpath: str):  # type: ignore[no-untyped-def]
    if not subpath or subpath.startswith("api/") or subpath.startswith("assets/"):
        return RedirectResponse(url="/wealth/login")
    if (subpath == 'data-center/announcements' or subpath.startswith('data-center/announcements/')) and not announcements_enabled(get_settings()):
        return PlainTextResponse('当前部署不提供上市公司公告模块',status_code=404)
    if subpath.rstrip("/") == "data-center/data-audit" and not data_audit_enabled(get_settings()):
        return PlainTextResponse("当前部署不提供数据审计模块", status_code=404)
    if subpath.rstrip("/") == "exploration/etf-activity" and not etf_activity_enabled(settings):
        return PlainTextResponse("当前部署不提供 ETF 动态模块", status_code=404)
    if subpath.rstrip("/") == "exploration/market-margin" and not market_margin_enabled(settings):
        return PlainTextResponse("当前部署不提供沪深两融走势", status_code=404)
    if subpath.rstrip("/") == "exploration/weekly-review" and not weekly_review_enabled(settings):
        return PlainTextResponse("当前部署不提供每周复盘", status_code=404)
    return _wealth_app_response()


@app.get("/platform-check", include_in_schema=False)
def platform_check():  # type: ignore[no-untyped-def]
    if not settings.platform_check_enabled:
        return RedirectResponse(url="/api/docs")
    return FileResponse(Path(STATIC_DIR) / "platform-check.html")


@app.get("/app", include_in_schema=False)
def frontend_app_root():  # type: ignore[no-untyped-def]
    return _frontend_app_response()


@app.get("/app/{subpath:path}", include_in_schema=False)
def frontend_app_subpath(subpath: str):  # type: ignore[no-untyped-def]
    if subpath.startswith("api/"):
        return RedirectResponse(url="/app")
    return _frontend_app_response(subpath)


@app.get("/ops", include_in_schema=False)
def operations_console():  # type: ignore[no-untyped-def]
    return RedirectResponse(url="/app/ops")


@app.get("/ops/{subpath:path}", include_in_schema=False)
def operations_console_subpath(subpath: str):  # type: ignore[no-untyped-def]
    if not subpath or subpath.startswith("api/"):
        return RedirectResponse(url="/app/ops")
    return RedirectResponse(url=f"/app/ops/{subpath}")
