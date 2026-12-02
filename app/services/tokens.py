from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import SpotifyToken
from ..spotify import SpotifyClient, SpotifyError, refresh_access_token
from .logs import log_event


def get_valid_access_token(db: Session, user_id: int) -> str:
    """Devuelve un access token vigente; lo refresca si está por vencer."""
    token = db.scalar(select(SpotifyToken).where(SpotifyToken.user_id == user_id))
    if token is None:
        raise SpotifyError(
            "Tu usuario no tiene Spotify vinculado. Ve a Configuración y pulsa Vincular Spotify."
        )

    now = datetime.now(timezone.utc)
    if token.expires_at - timedelta(seconds=60) > now:
        return token.access_token

    data = refresh_access_token(token.refresh_token)
    token.access_token = data["access_token"]
    token.expires_at = now + timedelta(seconds=int(data.get("expires_in", 3600)))
    if data.get("refresh_token"):
        token.refresh_token = data["refresh_token"]
    if data.get("scope"):
        token.scope = data["scope"]
    log_event(db, "INFO", "Access token refrescado", module="conexion", user_id=user_id)
    db.commit()
    return token.access_token


@contextmanager
def spotify_client_for(db: Session, user_id: int):
    client = SpotifyClient(get_valid_access_token(db, user_id))
    try:
        yield client
    finally:
        client.close()
