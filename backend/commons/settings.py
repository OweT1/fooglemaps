from functools import lru_cache
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic_settings import BaseSettings, SettingsConfigDict

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
_ENV_FILE = _PROJECT_ROOT / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=_ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    environment: str = "local"

    poll_interval_minutes: int = 30
    ingest_cron: str = "30 8,13,18 * * *"
    ingest_timezone: str = "Asia/Singapore"
    ingestion_poll_interval_seconds: int = 30
    ingestion_stuck_after_seconds: int = 300
    posts_per_creator: int = 10
    instagram_creators: str = ""
    cors_origin: str = "http://localhost:5173"

    instagram_deal_creators: str = ""

    telegram_bot_token: str | None = None
    telegram_bot_username: str = "sg_free_promos_tracker_bot"
    telegram_webhook_secret: str | None = None
    telegram_app_url: str = "http://localhost:5174"
    telegram_initdata_max_age_seconds: int = 86400
    telepromos_cors_origin: str = "http://localhost:5174"
    telepromos_serve_frontend: bool = False
    telepromos_frontend_dist: str = ""

    postgres_url: str | None = None
    postgres_user: str | None = None
    postgres_password: str | None = None
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_db: str | None = None

    google_maps_api_key: str | None = None

    instagram_session_cookie: str | None = None
    instagram_force_session_cookie: bool = False
    instagram_session_file: str | None = None
    instagram_username: str | None = None
    instagram_password: str | None = None

    openrouter_api_key: str | None = None

    @property
    def is_production(self) -> bool:
        return self.environment.strip().lower() in {"prod", "production"}

    def should_serve_api_docs(self) -> bool:
        """Swagger UI, ReDoc, and the OpenAPI schema are local-only."""
        return not self.is_production

    @property
    def database_url(self) -> str:
        if self.postgres_url:
            url = self.postgres_url
            if url.startswith("postgres://"):
                url = "postgresql://" + url[len("postgres://"):]
            if url.startswith("postgresql://"):
                url = "postgresql+asyncpg://" + url[len("postgresql://"):]
            if url.startswith("postgresql+asyncpg://"):
                url = self._normalize_asyncpg_url(url)
            return url
        if not (self.postgres_user and self.postgres_password and self.postgres_db):
            raise ValueError(
                "Please set either 'POSTGRES_URL' or the respective 'POSTGRES' environmental variables."
            )
        return (
            f"postgresql+asyncpg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @staticmethod
    def _normalize_asyncpg_url(url: str) -> str:
        parts = urlsplit(url)
        query = dict(parse_qsl(parts.query, keep_blank_values=True))
        sslmode = query.pop("sslmode", None)
        if sslmode and "ssl" not in query:
            query["ssl"] = "disable" if sslmode == "disable" else "require"
        # libpq-only params not accepted by asyncpg.connect()
        for key in ("channel_binding", "target_session_attrs", "gssencmode", "krbsrvname"):
            query.pop(key, None)
        return urlunsplit(parts._replace(query=urlencode(query)))


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
