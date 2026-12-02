"""Creación de lotes de tareas y ejecución de tareas pendientes contra Spotify."""

import uuid
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..errors import ValidationFailed
from ..models import Playlist, Task, Track, User
from ..schemas import AddBatch, MoveBatch
from ..spotify import SpotifyError
from .logs import log_event
from .playlists import local_index_of, local_insert, local_move, local_remove
from .tokens import spotify_client_for

MAX_ATTEMPTS = 3
ACTION_LABELS = {"add": "Agregar", "move": "Mover", "remove": "Quitar"}


def today_local() -> date:
    return datetime.now(ZoneInfo(get_settings().app_timezone)).date()


def _ensure_exist(db: Session, track_ids: set[int], playlist_ids: set[int]) -> None:
    found_tracks = set(db.scalars(select(Track.id).where(Track.id.in_(list(track_ids)))).all())
    if found_tracks != track_ids:
        raise ValidationFailed("Hay canciones que no existen en el catálogo local")
    found_playlists = set(db.scalars(select(Playlist.id).where(Playlist.id.in_(list(playlist_ids)))).all())
    if found_playlists != playlist_ids:
        raise ValidationFailed("Hay playlists que no existen en el catálogo local")


def create_add_batch(db: Session, user: User, body: AddBatch) -> tuple[int, str]:
    """Crea tareas 'add'. Para cada destino, la primera canción va en la posición elegida
    y las siguientes van consecutivas. position=None significa agregar al final."""
    playlist_ids = [d.playlist_id for d in body.destinations]
    if len(set(playlist_ids)) != len(playlist_ids):
        raise ValidationFailed("Una playlist aparece más de una vez como destino")
    _ensure_exist(db, {i.track_id for i in body.items}, set(playlist_ids))

    batch_id = str(uuid.uuid4())
    created = 0
    for destination in body.destinations:
        for offset, item in enumerate(body.items):
            position = None if destination.position is None else destination.position + offset
            db.add(
                Task(
                    action="add",
                    status="pending",
                    track_id=item.track_id,
                    playlist_id=destination.playlist_id,
                    position=position,
                    scheduled_for=item.scheduled_for or today_local(),
                    days_projection=item.days_projection,
                    batch_id=batch_id,
                    created_by=user.id,
                )
            )
            created += 1

    log_event(db, "INFO", f"Lote creado: {created} tareas de agregado", module="tareas", user_id=user.id)
    db.commit()
    return created, batch_id


def create_move_batch(db: Session, user: User, body: MoveBatch) -> tuple[int, str]:
    _ensure_exist(
        db,
        {i.track_id for i in body.items},
        {i.playlist_id for i in body.items},
    )
    batch_id = str(uuid.uuid4())
    created = 0
    for item in body.items:
        current = local_index_of(db, item.playlist_id, item.track_id)
        if current is None:
            raise ValidationFailed("Una canción seleccionada no está en la playlist. Sincroniza y vuelve a intentar")
        db.add(
            Task(
                action="move",
                status="pending",
                track_id=item.track_id,
                playlist_id=item.playlist_id,
                from_position=current,
                position=item.position,
                scheduled_for=item.scheduled_for or today_local(),
                days_projection=item.days_projection,
                batch_id=batch_id,
                created_by=user.id,
            )
        )
        created += 1

    log_event(db, "INFO", f"Lote creado: {created} tareas de reposicionado", module="tareas", user_id=user.id)
    db.commit()
    return created, batch_id


# --- Ejecución --------------------------------------------------------------


def _execute(db: Session, task: Task) -> str:
    playlist = task.playlist
    track = task.track
    if task.created_by is None:
        raise SpotifyError("La tarea no tiene usuario asociado; no sabemos qué cuenta de Spotify usar")

    with spotify_client_for(db, task.created_by) as client:
        if task.action == "add":
            client.add_tracks(playlist.spotify_id, [track.uri], task.position)
            local_insert(db, playlist.id, track.id, task.position)
            where = "al final" if task.position is None else f"en la posición {task.position + 1}"
            return f"'{track.name}' agregada a '{playlist.name}' {where}"

        if task.action == "remove":
            client.remove_tracks(playlist.spotify_id, [track.uri])
            local_remove(db, playlist.id, track.id)
            return f"'{track.name}' quitada de '{playlist.name}'"

        if task.action == "move":
            current = local_index_of(db, playlist.id, track.id)
            if current is None:
                raise SpotifyError("La canción ya no está en la playlist")
            target = task.position
            # Spotify usa insert_before sobre la lista original; si bajamos, hay que compensar.
            insert_before = target + 1 if target > current else target
            client.move_track(playlist.spotify_id, current, insert_before)
            local_move(db, playlist.id, current, target)
            return f"'{track.name}' movida de la posición {current + 1} a la {target + 1} en '{playlist.name}'"

    raise SpotifyError(f"Acción desconocida: {task.action}")


def _process(db: Session, task_id: int) -> str:
    task = db.get(Task, task_id)
    try:
        message = _execute(db, task)
        task.status = "done"
        task.executed_at = datetime.now(timezone.utc)
        task.last_error = None
        task.attempts += 1
        log_event(db, "INFO", message, module="tareas", user_id=task.created_by)
        db.commit()
        return "done"
    except Exception as exc:  # noqa: BLE001 - cualquier fallo se registra y se reintenta
        db.rollback()
        task = db.get(Task, task_id)
        task.attempts += 1
        task.last_error = str(exc)[:1000]
        task.status = "pending" if task.attempts < MAX_ATTEMPTS else "error"
        log_event(
            db,
            "ERROR",
            f"Tarea {task_id} falló (intento {task.attempts}): {exc}",
            module="tareas",
            user_id=task.created_by,
        )
        db.commit()
        return task.status


def _claim_due_tasks(db: Session, limit: int) -> list[int]:
    """Marca como 'running' las tareas vencidas. SKIP LOCKED evita que dos procesos tomen la misma."""
    stmt = (
        select(Task)
        .where(Task.status == "pending", Task.scheduled_for <= today_local())
        .order_by(Task.scheduled_for, Task.id)
        .limit(limit)
        .with_for_update(skip_locked=True)
    )
    tasks = list(db.scalars(stmt).all())
    ids = [t.id for t in tasks]
    for task in tasks:
        task.status = "running"
    db.commit()
    return ids


def run_due_tasks(db: Session, limit: int = 100) -> dict:
    ids = _claim_due_tasks(db, limit)
    summary = {"procesadas": 0, "ok": 0, "error": 0, "reintentar": 0}
    for task_id in ids:
        outcome = _process(db, task_id)
        summary["procesadas"] += 1
        if outcome == "done":
            summary["ok"] += 1
        elif outcome == "error":
            summary["error"] += 1
        else:
            summary["reintentar"] += 1
    return summary
