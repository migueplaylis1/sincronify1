from fastapi import APIRouter, HTTPException
from sqlalchemy import or_, select
from sqlalchemy.orm import selectinload

from ..config import get_settings
from ..deps import DB, CurrentUser
from ..models import Task, Track
from ..schemas import AddBatch, MoveBatch, TaskOut, TaskUpdate
from ..services.logs import log_event
from ..services.tasks import create_add_batch, create_move_batch, run_due_tasks

router = APIRouter(prefix="/api/tasks", tags=["tareas"])


def _task_query():
    return select(Task).options(selectinload(Task.track), selectinload(Task.playlist))


@router.get("", response_model=list[TaskOut])
def list_tasks(
    user: CurrentUser,
    db: DB,
    status: str | None = None,
    playlist_id: int | None = None,
    q: str | None = None,
    limit: int = 300,
):
    stmt = _task_query().order_by(Task.scheduled_for.desc(), Task.id.desc()).limit(min(max(limit, 1), 1000))
    if status:
        stmt = stmt.where(Task.status == status)
    if playlist_id:
        stmt = stmt.where(Task.playlist_id == playlist_id)
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            Task.track_id.in_(
                select(Track.id).where(or_(Track.name.ilike(pattern), Track.artist.ilike(pattern)))
            )
        )
    return db.scalars(stmt).all()


@router.post("/batch")
def create_batch(body: AddBatch, user: CurrentUser, db: DB):
    created, batch_id = create_add_batch(db, user, body)
    return {"creadas": created, "batch_id": batch_id}


@router.post("/reposition")
def create_reposition(body: MoveBatch, user: CurrentUser, db: DB):
    created, batch_id = create_move_batch(db, user, body)
    return {"creadas": created, "batch_id": batch_id}


@router.patch("/{task_id}", response_model=TaskOut)
def update_task(task_id: int, body: TaskUpdate, user: CurrentUser, db: DB):
    task = db.scalar(_task_query().where(Task.id == task_id))
    if task is None:
        raise HTTPException(status_code=404, detail="Tarea no encontrada")
    if task.status != "pending":
        raise HTTPException(status_code=400, detail="Solo puedes editar tareas pendientes")
    changes = body.model_dump(exclude_unset=True)
    if "position" in changes:
        task.position = changes["position"]
    if changes.get("scheduled_for"):
        task.scheduled_for = changes["scheduled_for"]
    if "days_projection" in changes:
        task.days_projection = changes["days_projection"]
    log_event(db, "INFO", f"Tarea {task.id} editada", module="tareas", user_id=user.id)
    db.commit()
    return task


@router.delete("/{task_id}")
def delete_task(task_id: int, user: CurrentUser, db: DB):
    task = db.get(Task, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Tarea no encontrada")
    if task.status not in ("pending", "error"):
        raise HTTPException(status_code=400, detail="Solo puedes eliminar tareas pendientes o con error")
    db.delete(task)
    log_event(db, "INFO", f"Tarea {task_id} eliminada", module="tareas", user_id=user.id)
    db.commit()
    return {"ok": True}


@router.post("/run-now")
def run_now(user: CurrentUser, db: DB):
    summary = run_due_tasks(db, limit=get_settings().tasks_per_run)
    log_event(
        db,
        "INFO",
        f"Ejecución manual: {summary['procesadas']} tareas procesadas",
        module="tareas",
        user_id=user.id,
    )
    db.commit()
    return summary
