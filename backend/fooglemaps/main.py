import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from fastapi import FastAPI, Depends
from fastapi.middleware.cors import CORSMiddleware
import commons.logger
from sqlalchemy import select

from commons import settings
from commons.db import get_session_factory, close_session_factory, get_db_session
from commons.instagram import close_instagram_client
from commons.logger import logger
from fooglemaps.models import Creator
from fooglemaps.services import ingest_creator_posts
from sqlalchemy.ext.asyncio import AsyncSession
from fooglemaps.routers import auth_router, settings_router, posts_router, creators_router, places_router, cuisines_router

posts_per_creator = settings.posts_per_creator
_scheduler_task = None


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

async def sync_creators_from_config(session: AsyncSession):
    raw = settings.instagram_creators
    configured_usernames = {u.strip().lower() for u in raw.split(",") if u.strip()}

    result = await session.execute(select(Creator))
    all_creators = result.scalars().all()

    existing_usernames = {c.username: c for c in all_creators}

    for username in configured_usernames:
        if username in existing_usernames:
            creator = existing_usernames[username]
            if not creator.is_active:
                creator.is_active = True
                logger.info("Re-activated creator: {}", username)
        else:
            creator = Creator(username=username, is_active=True)
            session.add(creator)
            logger.info("Added creator from config: {}", username)

    for username, creator in existing_usernames.items():
        if username not in configured_usernames and creator.is_active:
            creator.is_active = False
            logger.info("De-activated creator (removed from config): {}", username)

    await session.commit()


async def ingestion_loop():
    cron = settings.ingest_cron
    tz_name = settings.ingest_timezone
    logger.info("Ingestion scheduler started (cron='{}' tz={})", cron, tz_name)
    while True:
        try:
            wait_seconds = _seconds_until_next_cron(cron, tz_name)
            next_run = datetime.now(ZoneInfo(tz_name)) + timedelta(seconds=wait_seconds)
            logger.info("Next ingestion at {} ({})", next_run.isoformat(timespec='seconds'), tz_name)
            await asyncio.sleep(wait_seconds)

            factory = await get_session_factory()
            async with factory() as session:
                await sync_creators_from_config(session)
                result = await session.execute(
                    select(Creator).where(Creator.is_active == True)
                )
                active_creators = result.scalars().all()
                if active_creators:
                    logger.info("Scheduled ingestion for {} creator(s)", len(active_creators))
                    for creator in active_creators:
                        await ingest_creator_posts(creator, session, posts_limit=posts_per_creator)
                    await session.commit()
                else:
                    logger.debug("No active creators to ingest")
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.error("Ingestion loop error: {}", e)
            await asyncio.sleep(60)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _scheduler_task
    logger.info("Starting up FoogleMaps server")
    await get_session_factory()
    _scheduler_task = asyncio.create_task(ingestion_loop())
    yield
    logger.info("Shutting down FoogleMaps server")
    if _scheduler_task and not _scheduler_task.done():
        _scheduler_task.cancel()
        try:
            await _scheduler_task
        except asyncio.CancelledError:
            pass
    await close_instagram_client()
    await close_session_factory()


app = FastAPI(lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.cors_origin],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router, prefix="/api/auth")
app.include_router(settings_router, prefix="/api/settings")
app.include_router(posts_router, prefix="/api/posts")
app.include_router(creators_router, prefix="/api/creators")
app.include_router(places_router, prefix="/api/places")
app.include_router(cuisines_router, prefix="/api/cuisines")


@app.get("/api/health")
async def health():
    logger.debug("Health check requested")
    return {"status": "ok"}


@app.post("/api/refresh")
async def refresh(
    session: AsyncSession = Depends(get_db_session),
):
    logger.info("Manual refresh triggered")
    await sync_creators_from_config(session)
    result = await session.execute(select(Creator).where(Creator.is_active == True))
    active_creators = result.scalars().all()
    counts = {}
    for creator in active_creators:
        count = await ingest_creator_posts(creator, session, posts_limit=posts_per_creator)
        counts[creator.username] = count
    await session.commit()
    logger.info("Manual refresh complete: {}", counts)
    return {"ingested": counts}
