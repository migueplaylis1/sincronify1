from datetime import datetime, timedelta

from fastapi import APIRouter, Request
from sqlalchemy import select

from ..config import get_settings
from ..deps import DB, AdminUser, CurrentUser
from ..models import SpotifyToken
from ..schemas import ConfigUpdate
from ..services import config as store
from ..services.logs import log_event
from ..urls import spotify_redirect_uri

router = APIRouter(prefix="/api/config", tags=["configuracion"])
settings = get_settings()


def _view(db, user) -> dict:
    hours = int(store.get_config(db, "sync_interval_hours", str(settings.default_sync_interval_hours)))
    last_run = store.get_config(db, "last_worker_run")
    next_run = None
    if last_run:
        next_run = (datetime.fromisoformat(last_run) + timedelta(hours=hours)).isoformat()
    connected = db.scalar(select(SpotifyToken.id).where(SpotifyToken.user_id == user.id)) is not None
    return {
        "sync_interval_hours": hours,
        "last_run_at": last_run,
        "next_run_at": next_run,
        "spotify_connected": connected,
    }


@router.get("")
def get_config_view(request: Request, user: CurrentUser, db: DB):
    return {**_view(db, user), "spotify_redirect_uri": spotify_redirect_uri(request)}


@router.put("")
def update_config(body: ConfigUpdate, request: Request, admin: AdminUser, db: DB):
    store.set_config(db, "sync_interval_hours", body.sync_interval_hours)
    log_event(
        db,
        "INFO",
        f"Intervalo de sincronización cambiado a {body.sync_interval_hours} h",
        module="configuracion",
        user_id=admin.id,
    )
    db.commit()
    return {**_view(db, admin), "spotify_redirect_uri": spotify_redirect_uri(request)}
