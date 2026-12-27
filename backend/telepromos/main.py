import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import commons.logger  # noqa: F401  (configures loguru)
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from commons import settings
from commons.db import get_session_factory, close_session_factory
from commons.instagram import close_instagram_client
from commons.logger import logger
from telepromos.bot import get_bot
from telepromos.routers import (
    admin_router,
    bookmarks_router,
    brands_admin_router,
    deals_admin_router,
    deals_router,
    ingestion_admin_router,
    me_router,
    refresh_router,
    telegram_router,
)
from telepromos.services import enqueue_ingestion_run
from telepromos.worker import get_ingestion_health, ingestion_poller_loop

posts_per_creator = settings.posts_per_creator
_scheduler_task = None
_poller_task = None


def _cron_matches(expr: str, dt: datetime) -> bool:
    parts = expr.split()
    if len(parts) != 5:
        raise ValueError("INGEST_CRON must have 5 fields: 'min hour day month dow'")
    minute, hour, dom, month, dow = parts

    def match(field: str, value: int) -> bool:
        for part in field.split(","):
            part = part.strip()
            if part == "*":
                return True
            if part.startswith("*/"):
                step = int(part[2:])
                if step > 0 and value % step == 0:
                    return True
                continue
            if "-" in part:
                start, end = part.split("-", 1)
                if int(start) <= value <= int(end):
                    return True
                continue
            if int(part) == value:
                return True
        return False

    cron_dow = (dt.weekday() + 1) % 7  # 0=Sun ... 6=Sat
    return (
        match(minute, dt.minute)
        and match(hour, dt.hour)
        and match(dom, dt.day)
        and match(month, dt.month)
        and match(dow, cron_dow)
    )


def _seconds_until_next_cron(expr: str, tz_name: str) -> float:
    tz = ZoneInfo(tz_name)
    now = datetime.now(tz).replace(second=0, microsecond=0)
    cursor = now + timedelta(minutes=1)
    for _ in range(366 * 24 * 60):
        if _cron_matches(expr, cursor):
            return max((cursor - datetime.now(tz)).total_seconds(), 0.0)
        cursor += timedelta(minutes=1)
    raise ValueError(f"No next run found for cron: {expr}")


async def sync_telegram_bot() -> None:
    """Point the bot webhook at this deployment and set the Mini App menu button."""
    if not settings.telegram_app_url.startswith("https://"):
        logger.info("Skipping bot webhook sync (TELEGRAM_APP_URL is not https)")
        return
    bot = get_bot()
    try:
        ok = await bot.set_webhook(
            f"{settings.telegram_app_url}/telegram/webhook",
            secret_token=settings.telegram_webhook_secret,
            allowed_updates=["message"],
        )
        if ok:
            await bot.set_chat_menu_button()
            logger.info("Bot webhook + chat menu button synced to {}", settings.telegram_app_url)
    except Exception as e:
        logger.error("Bot webhook sync failed: {}", e)


async def deals_ingestion_loop() -> None:
    """Enqueue a scheduled ingestion run whenever the cron fires.

    The poller (see ``telepromos.worker``) is responsible for actually
    processing the queued run, so a restarting/down request can't kill it.
    """
    cron = settings.ingest_cron
    tz_name = settings.ingest_timezone
    logger.info("TelePromos deals ingestion cron started (cron='{}' tz={})", cron, tz_name)
    while True:
        try:
            wait_seconds = _seconds_until_next_cron(cron, tz_name)
            next_run = datetime.now(ZoneInfo(tz_name)) + timedelta(seconds=wait_seconds)
            logger.info("Next deal ingestion at {} ({})", next_run.isoformat(timespec='seconds'), tz_name)
            await asyncio.sleep(wait_seconds)

            factory = await get_session_factory()
            async with factory() as session:
                run = await enqueue_ingestion_run(
                    session,
                    trigger="scheduled",
                    posts_limit=posts_per_creator,
                    notify=True,
                )
                logger.info("Scheduled deal ingestion queued as run {}", run.id)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.error("TelePromos deals ingestion loop error: {}", e)
            await asyncio.sleep(60)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _scheduler_task, _poller_task
    logger.info("Starting up TelePromos server")
    await get_session_factory()
    _scheduler_task = asyncio.create_task(deals_ingestion_loop())
    _poller_task = asyncio.create_task(ingestion_poller_loop())
    await sync_telegram_bot()
    yield
    logger.info("Shutting down TelePromos server")
    for task in (_scheduler_task, _poller_task):
        if task and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
    await close_instagram_client()
    await close_session_factory()


_serve_api_docs = settings.should_serve_api_docs()
_docs_prefix = "/api" if settings.telepromos_serve_frontend else ""
_docs_url = f"{_docs_prefix}/docs" if _serve_api_docs else None
_redoc_url = f"{_docs_prefix}/redoc" if _serve_api_docs else None
_openapi_url = f"{_docs_prefix}/openapi.json" if _serve_api_docs else None

app = FastAPI(
    title="TelePromos API",
    version="0.8.0",
    lifespan=lifespan,
    docs_url=_docs_url,
    redoc_url=_redoc_url,
    openapi_url=_openapi_url,
    description=(
        "Backend for TelePromos, the Telegram Mini App for Singapore food deals. "
        "Deals are scraped from Instagram via instagrapi, extracted with an LLM, "
        "and geocoded to PostGIS points."
        + (
            "\n\nInteractive docs: [/api/docs](/api/docs) (Swagger UI) and "
            "[/api/redoc](/api/redoc) when frontend is served."
            if _serve_api_docs
            else ""
        )
    ),
    openapi_tags=[
        {"name": "deals", "description": "Food deals listing and detail (GeoJSON for the map)."},
        {"name": "refresh", "description": "Manual ingestion trigger for deal sources."},
        {"name": "admin", "description": "Read-only DB inspection endpoints (X-Admin-Secret required)."},
        {"name": "admin-deals", "description": "Admin deal management (Telegram admin required)."},
        {"name": "admin-brands", "description": "Admin brand management (Telegram admin required)."},
        {"name": "admin-ingestion", "description": "Admin deal ingestion runs (Telegram admin required)."},
        {"name": "me", "description": "Telegram-authenticated user endpoints."},
        {"name": "telegram", "description": "Telegram bot webhook."},
    ],
    swagger_ui_parameters={
        "docExpansion": "none",
        "filter": True,
        "defaultModelsExpandDepth": -1,
    },
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.telepromos_cors_origin],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(deals_router, prefix="/api/deals")
app.include_router(deals_admin_router)
app.include_router(brands_admin_router)
app.include_router(ingestion_admin_router)
app.include_router(me_router)
app.include_router(bookmarks_router)
app.include_router(refresh_router, prefix="/api/refresh")
app.include_router(admin_router)
app.include_router(telegram_router)

if not settings.telepromos_serve_frontend:

    @app.get("/", include_in_schema=False)
    async def root():
        return RedirectResponse("/docs")


@app.get("/api/config", tags=["telegram"])
async def app_config():
    return {"telegram_bot_username": settings.telegram_bot_username}


@app.get("/health")
async def health():
    logger.debug("TelePromos health check requested")
    return {"status": "ok", "ingestion": get_ingestion_health()}


if _serve_api_docs and settings.telepromos_serve_frontend:

    @app.get("/docs", include_in_schema=False)
    async def docs_redirect():
        return RedirectResponse("/api/docs")


if settings.telepromos_serve_frontend:
    dist_dir = Path(settings.telepromos_frontend_dist or "frontend/telepromos/dist")
    if dist_dir.is_dir():
        dist_dir = dist_dir.resolve()
        assets_dir = dist_dir / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        async def spa_fallback(full_path: str):
            if full_path.startswith("api/") or full_path.startswith("telegram/"):
                raise HTTPException(status_code=404, detail="Not found")
            if full_path:
                candidate = (dist_dir / full_path).resolve()
                if candidate.is_relative_to(dist_dir) and candidate.is_file():
                    return FileResponse(candidate)
            return FileResponse(dist_dir / "index.html", headers={"Cache-Control": "no-cache"})

        logger.info("Serving TelePromos Mini App frontend from {}", dist_dir)
    else:
        logger.warning(
            "TELEPROMOS_SERVE_FRONTEND is true but {} does not exist", dist_dir
        )
