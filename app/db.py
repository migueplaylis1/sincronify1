import threading
from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import NullPool

from .config import get_settings, normalize_db_url

settings = get_settings()


class Base(DeclarativeBase):
    pass


def _clean_url(url: str) -> str:
    # Quita espacios y comillas que a veces se cuelan al pegar la variable en Vercel.
    return normalize_db_url(url.strip().strip('"').strip("'"))


_engine: Engine | None = None
_engine_lock = threading.Lock()


def get_engine() -> Engine:
    """Crea el motor de base de datos la primera vez que se necesita (no al arrancar)."""
    global _engine
    if _engine is None:
        with _engine_lock:
            if _engine is None:
                kwargs: dict = {"pool_pre_ping": True}
                if settings.is_serverless:
                    # En Vercel cada función vive poco; un pool de conexiones agotaría la base.
                    kwargs = {"poolclass": NullPool}
                _engine = create_engine(_clean_url(settings.database_url), **kwargs)
                SessionLocal.configure(bind=_engine)
    return _engine


SessionLocal = sessionmaker(autoflush=False, expire_on_commit=False)


class _LazyEngine:
    """Permite usar `engine` como antes, pero lo crea solo al usarlo."""

    def __getattr__(self, name):
        return getattr(get_engine(), name)


engine = _LazyEngine()

_tables_ready = False
_tables_lock = threading.Lock()


def ensure_tables() -> None:
    """Crea las tablas que falten (una vez por proceso). No borra ni modifica tablas existentes."""
    global _tables_ready
    get_engine()
    if _tables_ready or not settings.auto_create_tables:
        return
    with _tables_lock:
        if _tables_ready:
            return
        from . import models  # noqa: F401 - registra los modelos

        Base.metadata.create_all(get_engine())
        _tables_ready = True


def get_db() -> Generator[Session, None, None]:
    ensure_tables()
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
