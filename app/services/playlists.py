"""Sincronización de playlists con Spotify y manejo del orden local de las canciones."""

from datetime import datetime, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..models import Playlist, PlaylistTrack, Track, User
from ..spotify import SpotifyClient, SpotifyError
from .logs import log_event
from .tokens import spotify_client_for


# --- Catálogo ---------------------------------------------------------------


def upsert_track(db: Session, obj: dict) -> Track:
    track = db.scalar(select(Track).where(Track.spotify_id == obj["id"]))
    if track is None:
        track = Track(spotify_id=obj["id"])
        db.add(track)

    album = obj.get("album") or {}
    images = album.get("images") or []
    artists = ", ".join(a.get("name", "") for a in obj.get("artists") or [])

    track.uri = obj.get("uri") or f"spotify:track:{obj['id']}"
    track.name = (obj.get("name") or "Sin título")[:400]
    track.artist = artists[:400]
    track.album = (album.get("name") or "")[:400]
    track.album_image_url = images[-1].get("url") if images else None
    track.duration_ms = obj.get("duration_ms") or 0
    db.flush()  # para que el id exista antes de usarlo en playlist_tracks
    return track


def _total_tracks(remote: dict) -> int:
    for key in ("tracks", "items"):
        value = remote.get(key)
        if isinstance(value, dict):
            return int(value.get("total", 0) or 0)
    return 0


def _apply_remote_meta(playlist: Playlist, remote: dict) -> None:
    images = remote.get("images") or []
    owner = remote.get("owner") or {}
    playlist.name = (remote.get("name") or "Sin nombre")[:300]
    playlist.description = remote.get("description") or ""
    playlist.owner_name = (owner.get("display_name") or "")[:200]
    playlist.image_url = images[0].get("url") if images else None
    playlist.snapshot_id = remote.get("snapshot_id")
    playlist.total_tracks = _total_tracks(remote)


def sync_playlist_tracks(db: Session, playlist: Playlist, client: SpotifyClient) -> None:
    """Reemplaza el orden local de la playlist por el que tiene Spotify."""
    items = client.playlist_items(playlist.spotify_id)
    db.execute(delete(PlaylistTrack).where(PlaylistTrack.playlist_id == playlist.id))
    for position, obj in enumerate(items):
        track = upsert_track(db, obj)
        db.add(PlaylistTrack(playlist_id=playlist.id, track_id=track.id, position=position))
    playlist.total_tracks = len(items)
    playlist.synced_at = datetime.now(timezone.utc)
    db.flush()


def import_playlists(db: Session, user: User, spotify_ids: list[str] | None = None) -> int:
    """Importa playlists del usuario. spotify_ids=None importa todas."""
    count = 0
    with spotify_client_for(db, user.id) as client:
        for remote in client.my_playlists():
            if not remote or not remote.get("id"):
                continue
            if spotify_ids is not None and remote["id"] not in spotify_ids:
                continue

            playlist = db.scalar(select(Playlist).where(Playlist.spotify_id == remote["id"]))
            if playlist is None:
                playlist = Playlist(spotify_id=remote["id"], genres=[])
                db.add(playlist)
            _apply_remote_meta(playlist, remote)
            db.flush()

            try:
                sync_playlist_tracks(db, playlist, client)
                db.commit()
                count += 1
            except SpotifyError as exc:
                name = remote.get("name")
                db.rollback()
                log_event(
                    db, "ERROR", f"No se pudo importar '{name}': {exc}", module="importacion", user_id=user.id
                )
                db.commit()

    log_event(db, "INFO", f"Importación completada: {count} playlists", module="importacion", user_id=user.id)
    db.commit()
    return count


# --- Orden local -------------------------------------------------------------
# Estas funciones reflejan en la base de datos lo que Spotify hace en la playlist,
# para que la vista de posiciones siempre muestre el orden real.


def _ordered_rows(db: Session, playlist_id: int) -> list[PlaylistTrack]:
    stmt = (
        select(PlaylistTrack)
        .where(PlaylistTrack.playlist_id == playlist_id)
        .order_by(PlaylistTrack.position, PlaylistTrack.id)
    )
    return list(db.scalars(stmt).all())


def _renumber(rows: list[PlaylistTrack]) -> None:
    for index, row in enumerate(rows):
        row.position = index


def local_index_of(db: Session, playlist_id: int, track_id: int) -> int | None:
    for row in _ordered_rows(db, playlist_id):
        if row.track_id == track_id:
            return row.position
    return None


def local_insert(db: Session, playlist_id: int, track_id: int, position: int | None) -> None:
    rows = _ordered_rows(db, playlist_id)
    index = len(rows) if position is None else min(max(position, 0), len(rows))
    new_row = PlaylistTrack(playlist_id=playlist_id, track_id=track_id, position=index)
    db.add(new_row)
    rows.insert(index, new_row)
    _renumber(rows)


def local_remove(db: Session, playlist_id: int, track_id: int) -> None:
    rows = _ordered_rows(db, playlist_id)
    kept = []
    for row in rows:
        if row.track_id == track_id:
            db.delete(row)
        else:
            kept.append(row)
    _renumber(kept)


def local_move(db: Session, playlist_id: int, from_index: int, to_index: int) -> None:
    rows = _ordered_rows(db, playlist_id)
    if not 0 <= from_index < len(rows):
        raise SpotifyError("La posición actual ya no coincide con la playlist; sincroniza y vuelve a intentar")
    row = rows.pop(from_index)
    rows.insert(min(max(to_index, 0), len(rows)), row)
    _renumber(rows)
