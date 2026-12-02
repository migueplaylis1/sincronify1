from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import or_, select

from ..deps import DB, CurrentUser
from ..models import Track
from ..schemas import TrackOut
from ..services.links import resolve_links
from ..services.logs import log_event
from ..services.playlists import upsert_track
from ..services.tokens import spotify_client_for
from ..spotify import parse_track_id

router = APIRouter(prefix="/api/tracks", tags=["canciones"])


class TrackFromUrl(BaseModel):
    url: str


class LinksIn(BaseModel):
    text: str


class LinksResult(BaseModel):
    tracks: list[TrackOut]
    report: list[dict]


@router.get("", response_model=list[TrackOut])
def search_tracks(user: CurrentUser, db: DB, q: str = "", limit: int = 50):
    stmt = select(Track).order_by(Track.name).limit(min(max(limit, 1), 200))
    term = q.strip()
    if term:
        pattern = f"%{term}%"
        stmt = stmt.where(or_(Track.name.ilike(pattern), Track.artist.ilike(pattern)))
    return db.scalars(stmt).all()


@router.post("/from-url", response_model=TrackOut)
def add_track_from_url(body: TrackFromUrl, user: CurrentUser, db: DB):
    spotify_id = parse_track_id(body.url)
    if not spotify_id:
        raise HTTPException(status_code=400, detail="No reconozco ese enlace o ID de canción de Spotify")
    existing = db.scalar(select(Track).where(Track.spotify_id == spotify_id))
    if existing:
        return existing
    with spotify_client_for(db, user.id) as client:
        obj = client.get_track(spotify_id)
    track = upsert_track(db, obj)
    log_event(db, "INFO", f"Canción agregada al catálogo: {track.name}", module="catalogo", user_id=user.id)
    db.commit()
    return track


@router.post("/from-links", response_model=LinksResult)
def add_tracks_from_links(body: LinksIn, user: CurrentUser, db: DB):
    """Acepta un texto con enlaces de canciones y/o playlists de Spotify (uno por línea o separados por espacios)."""
    return resolve_links(db, user, body.text)
