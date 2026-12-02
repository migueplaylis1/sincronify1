import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select

from ..config import get_settings
from ..deps import DB, CurrentUser
from ..models import SpotifyToken
from ..services.logs import log_event
from ..services.tokens import spotify_client_for
from ..spotify import SpotifyError, authorization_url, exchange_code
from ..urls import public_base_url, spotify_redirect_uri

router = APIRouter(prefix="/api/spotify", tags=["spotify"])
settings = get_settings()


def _front(request: Request, params: str) -> str:
    return f"{public_base_url(request)}/?{params}#/config"


@router.get("/login")
def spotify_login(request: Request, user: CurrentUser):
    if not settings.spotify_client_id or not settings.spotify_client_secret:
        raise HTTPException(
            status_code=500,
            detail="Faltan SPOTIFY_CLIENT_ID o SPOTIFY_CLIENT_SECRET en las variables de entorno",
        )
    state = secrets.token_urlsafe(24)
    redirect_uri = spotify_redirect_uri(request)
    request.session["spotify_state"] = state
    request.session["spotify_user_id"] = user.id
    request.session["spotify_redirect_uri"] = redirect_uri
    return RedirectResponse(authorization_url(state, redirect_uri), status_code=302)


@router.get("/redirect-uri")
def show_redirect_uri(request: Request, user: CurrentUser):
    """Muestra la URL exacta que debes registrar en el dashboard de Spotify."""
    return {"redirect_uri": spotify_redirect_uri(request)}


@router.get("/callback", name="spotify_callback")
def spotify_callback(
    request: Request,
    db: DB,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
):
    expected = request.session.pop("spotify_state", None)
    user_id = request.session.pop("spotify_user_id", None)
    redirect_uri = request.session.pop("spotify_redirect_uri", None) or spotify_redirect_uri(request)
    if error or not code or not expected or state != expected or not user_id:
        return RedirectResponse(_front(request, "spotify=error"), status_code=302)

    try:
        data = exchange_code(code, redirect_uri)
    except SpotifyError as exc:
        log_event(db, "ERROR", f"No se pudo vincular Spotify: {exc}", module="conexion", user_id=user_id)
        db.commit()
        return RedirectResponse(_front(request, "spotify=error"), status_code=302)

    token = db.scalar(select(SpotifyToken).where(SpotifyToken.user_id == user_id))
    if token is None:
        token = SpotifyToken(
            user_id=user_id, access_token="", refresh_token="", expires_at=datetime.now(timezone.utc)
        )
        db.add(token)
    token.access_token = data["access_token"]
    token.refresh_token = data.get("refresh_token") or token.refresh_token
    token.expires_at = datetime.now(timezone.utc) + timedelta(seconds=int(data.get("expires_in", 3600)))
    token.scope = data.get("scope", "")
    log_event(db, "INFO", "Cuenta de Spotify vinculada", module="conexion", user_id=user_id)
    db.commit()
    return RedirectResponse(_front(request, "spotify=ok"), status_code=302)


@router.get("/status")
def spotify_status(user: CurrentUser, db: DB):
    token = db.scalar(select(SpotifyToken).where(SpotifyToken.user_id == user.id))
    return {"connected": token is not None, "expires_at": token.expires_at if token else None}


@router.get("/playlists")
def spotify_playlists(user: CurrentUser, db: DB):
    """Lista en vivo las playlists de la cuenta de Spotify (para elegir cuáles importar)."""
    with spotify_client_for(db, user.id) as client:
        remote = client.my_playlists()
    result = []
    for p in remote:
        if not p or not p.get("id"):
            continue
        images = p.get("images") or []
        total_source = p.get("tracks") if isinstance(p.get("tracks"), dict) else p.get("items")
        result.append(
            {
                "spotify_id": p["id"],
                "name": p.get("name") or "Sin nombre",
                "owner": (p.get("owner") or {}).get("display_name") or "",
                "image_url": images[0].get("url") if images else None,
                "total_tracks": (total_source or {}).get("total", 0) if isinstance(total_source, dict) else 0,
            }
        )
    return result
