from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from ..constants import GENRES
from ..deps import DB, CurrentUser
from ..models import Playlist, PlaylistTrack
from ..schemas import GenresUpdate, ImportIn, PlaylistDetail, PlaylistOut
from ..services.logs import log_event
from ..services.playlists import import_playlists, sync_playlist_tracks
from ..services.tokens import spotify_client_for
from ..spotify import SpotifyError

router = APIRouter(prefix="/api/playlists", tags=["playlists"])


def _get_playlist(db, playlist_id: int) -> Playlist:
    playlist = db.get(Playlist, playlist_id)
    if playlist is None:
        raise HTTPException(status_code=404, detail="Playlist no encontrada")
    return playlist


@router.get("", response_model=list[PlaylistOut])
def list_playlists(user: CurrentUser, db: DB, genre: str | None = None, q: str | None = None):
    stmt = select(Playlist).order_by(Playlist.name)
    if genre:
        stmt = stmt.where(Playlist.genres.any(genre))
    if q and q.strip():
        stmt = stmt.where(Playlist.name.ilike(f"%{q.strip()}%"))
    return db.scalars(stmt).all()


@router.get("/{playlist_id}", response_model=PlaylistDetail)
def get_playlist(playlist_id: int, user: CurrentUser, db: DB):
    stmt = (
        select(Playlist)
        .where(Playlist.id == playlist_id)
        .options(selectinload(Playlist.tracks).selectinload(PlaylistTrack.track))
    )
    playlist = db.scalar(stmt)
    if playlist is None:
        raise HTTPException(status_code=404, detail="Playlist no encontrada")
    return playlist


@router.patch("/{playlist_id}/genres", response_model=PlaylistOut)
def set_genres(playlist_id: int, body: GenresUpdate, user: CurrentUser, db: DB):
    playlist = _get_playlist(db, playlist_id)
    invalid = [g for g in body.genres if g not in GENRES]
    if invalid:
        raise HTTPException(status_code=400, detail=f"Géneros no válidos: {', '.join(invalid)}")
    playlist.genres = sorted(set(body.genres))
    log_event(
        db,
        "INFO",
        f"Géneros de '{playlist.name}' actualizados: {', '.join(playlist.genres) or 'ninguno'}",
        module="playlists",
        user_id=user.id,
    )
    db.commit()
    return playlist


@router.post("/import")
def import_(body: ImportIn, user: CurrentUser, db: DB):
    count = import_playlists(db, user, body.spotify_ids)
    return {"importadas": count}


@router.post("/sync-all")
def sync_all(user: CurrentUser, db: DB):
    playlists = db.scalars(select(Playlist)).all()
    ok = 0
    errors: list[str] = []
    with spotify_client_for(db, user.id) as client:
        for playlist in playlists:
            try:
                sync_playlist_tracks(db, playlist, client)
                db.commit()
                ok += 1
            except SpotifyError as exc:
                errors.append(f"{playlist.name}: {exc}")
                db.rollback()
    log_event(
        db,
        "INFO" if not errors else "WARNING",
        f"Sincronización completa: {ok} playlists, {len(errors)} con error",
        module="sincronizacion",
        user_id=user.id,
    )
    db.commit()
    return {"sincronizadas": ok, "errores": errors}


@router.post("/{playlist_id}/sync")
def sync_one(playlist_id: int, user: CurrentUser, db: DB):
    playlist = _get_playlist(db, playlist_id)
    with spotify_client_for(db, user.id) as client:
        sync_playlist_tracks(db, playlist, client)
    log_event(db, "INFO", f"Playlist '{playlist.name}' sincronizada", module="sincronizacion", user_id=user.id)
    db.commit()
    return {"ok": True, "canciones": playlist.total_tracks}


@router.delete("/{playlist_id}")
def remove_from_catalog(playlist_id: int, user: CurrentUser, db: DB):
    """Quita la playlist del catálogo local. No borra nada en Spotify."""
    playlist = _get_playlist(db, playlist_id)
    name = playlist.name
    db.delete(playlist)
    log_event(db, "WARNING", f"Playlist '{name}' quitada del catálogo local", module="playlists", user_id=user.id)
    db.commit()
    return {"ok": True}
