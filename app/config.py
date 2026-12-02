import os
from functools import lru_cache

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_SECRET = "cambia-esta-clave"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Acepta DATABASE_URL o POSTGRES_URL (nombre que usan Vercel y Neon).
    database_url: str = Field(
        default="postgresql+psycopg://syncronify:syncronify@localhost:5432/syncronify",
        validation_alias=AliasChoices("DATABASE_URL", "POSTGRES_URL", "database_url"),
    )
    secret_key: str = DEFAULT_SECRET

    # Si se dejan vacías, se calculan a partir de la dirección con la que entras a la app.
    frontend_url: str = ""
    spotify_redirect_uri: str = ""

    session_https_only: bool = False
    allow_registration: bool = True  # registro público; pon false para cerrarlo

    spotify_client_id: str = ""
    spotify_client_secret: str = ""
    spotify_items_segment: str = "items"

    default_sync_interval_hours: int = 12
    app_timezone: str = "America/Caracas"
    auto_create_tables: bool = True  # crea las tablas la primera vez que se usa la base

    # Vercel envía este valor en la cabecera Authorization al llamar al cron.
    cron_secret: str = ""
    tasks_per_run: int = 50

    @property
    def is_serverless(self) -> bool:
        return bool(os.environ.get("VERCEL"))


@lru_cache
def get_settings() -> Settings:
    return Settings()


def normalize_db_url(url: str) -> str:
    """Vercel, Neon y Render entregan 'postgres://' o 'postgresql://'; SQLAlchemy necesita el driver."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url
