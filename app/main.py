import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.sessions import SessionMiddleware

from . import models  # noqa: F401 - registra las tablas en Base.metadata
from .config import DEFAULT_SECRET, get_settings
from .db import SessionLocal, ensure_tables
from .errors import ValidationFailed
from .routers import (
    auth,
    config as config_router,
    cron,
    logs,
    playlists,
    spotify_auth,
    tasks,
    tracks,
    users,
)
from .spotify import SpotifyError

settings = get_settings()
STATIC_DIR = Path(__file__).resolve().parent / "static"
log = logging.getLogger("syncronify")

if settings.secret_key == DEFAULT_SECRET:
    log.warning("SECRET_KEY usa el valor por defecto. Define una clave propia antes de publicar.")

app = FastAPI(title="Syncronify", version="1.1.0")

app.add_middleware(
    SessionMiddleware,
    secret_key=settings.secret_key,
    same_site="lax",
    # En Vercel siempre hay HTTPS, así que la cookie de sesión se marca como segura.
    https_only=settings.session_https_only or settings.is_serverless,
    max_age=60 * 60 * 12,
)


@app.exception_handler(SpotifyError)
async def spotify_error_handler(request: Request, exc: SpotifyError):
    return JSONResponse(status_code=502, content={"detail": str(exc)})


@app.exception_handler(ValidationFailed)
async def validation_error_handler(request: Request, exc: ValidationFailed):
    return JSONResponse(status_code=400, content={"detail": str(exc)})


@app.exception_handler(SQLAlchemyError)
async def database_error_handler(request: Request, exc: SQLAlchemyError):
    log.exception("Error de base de datos")
    return JSONResponse(
        status_code=500,
        content={"detail": "Error de base de datos. Revisa DATABASE_URL y los logs del servidor."},
    )


for router in (
    auth.router,
    users.router,
    spotify_auth.router,
    playlists.router,
    tracks.router,
    tasks.router,
    logs.router,
    config_router.router,
    cron.router,
):
    app.include_router(router)


@app.get("/api/health", tags=["sistema"])
def health():
    """Comprueba que la app responde y que la base de datos está accesible."""
    try:
        ensure_tables()
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
        database = "ok"
    except Exception as exc:  # noqa: BLE001
        database = f"error: {type(exc).__name__}"
    return {
        "ok": database == "ok",
        "database": database,
        "spotify_configurado": bool(settings.spotify_client_id and settings.spotify_client_secret),
        "registro_abierto": settings.allow_registration,
        "cron_configurado": bool(settings.cron_secret),
    }


# check_dir=False evita que la app se caiga al arrancar si la carpeta no se empaquetó.
app.mount("/static", StaticFiles(directory=STATIC_DIR, check_dir=False), name="static")


def _page(name: str):
    path = STATIC_DIR / name
    if not path.is_file():
        return JSONResponse(
            status_code=500,
            content={"detail": f"No se encontró {name}. Revisa que app/static esté en el repositorio."},
        )
    return FileResponse(path)


@app.get("/", include_in_schema=False)
def index():
    return _page("index.html")


@app.get("/registro", include_in_schema=False)
def registro():
    return _page("registro.html")
