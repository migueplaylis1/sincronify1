"""Resuelve enlaces pegados de Spotify (canciones y playlists) a canciones del catálogo local."""

from sqlalchemy.orm import Session

from ..errors import ValidationFailed
from ..models import User
from ..spotify import SpotifyError, parse_links
from .logs import log_event
from .playlists import upsert_track
from .tokens import spotify_client_for

MAX_LINKS = 200
MAX_TRACKS_PER_PLAYLIST = 500


def resolve_links(db: Session, user: User, text: str) -> dict:
    entries = parse_links(text)
    if not entries:
        raise ValidationFailed("No encontré enlaces de Spotify en el texto")
    if len(entries) > MAX_LINKS:
        raise ValidationFailed(f"Pega como máximo {MAX_LINKS} enlaces a la vez")

    tracks = []
    seen_ids: set[int] = set()
    report: list[dict] = []

    with spotify_client_for(db, user.id) as client:
        for kind, spotify_id, raw in entries:
            if kind == "invalid":
                report.append({"link": raw, "ok": False, "error": "No reconozco este enlace de Spotify"})
                continue
            try:
                # Las llamadas a Spotify van antes de escribir en la base; si fallan, no queda nada a medias.
                if kind == "track":
                    objects = [client.get_track(spotify_id)]
                    name = objects[0].get("name") or "Sin título"
                else:
                    name = client.get_playlist_name(spotify_id)
                    objects = client.playlist_items(spotify_id)[:MAX_TRACKS_PER_PLAYLIST]

                found = 0
                for obj in objects:
                    if not obj or not obj.get("id"):
                        continue
                    track = upsert_track(db, obj)
                    if track.id not in seen_ids:
                        seen_ids.add(track.id)
                        tracks.append(track)
                        found += 1
                report.append({"link": raw, "ok": True, "kind": kind, "name": name, "count": found})
            except SpotifyError as exc:
                report.append({"link": raw, "ok": False, "error": str(exc)})

    ok_count = sum(1 for r in report if r["ok"])
    log_event(
        db,
        "INFO" if ok_count == len(report) else "WARNING",
        f"Enlaces procesados: {ok_count} de {len(report)} correctos, {len(tracks)} canciones encontradas",
        module="catalogo",
        user_id=user.id,
    )
    db.commit()
    return {"tracks": tracks, "report": report}
