"""Ejecución programada de tareas: la usan el cron de Vercel y worker.py (Render o manual)."""

from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from ..config import get_settings
from . import config as store
from .logs import log_event
from .tasks import run_due_tasks


def run_scheduled(db: Session, force: bool = False) -> dict:
    settings = get_settings()
    hours = int(store.get_config(db, "sync_interval_hours", str(settings.default_sync_interval_hours)))
    now = datetime.now(timezone.utc)

    last = store.get_config(db, "last_worker_run")
    if last and not force and now - datetime.fromisoformat(last) < timedelta(hours=hours):
        return {"ejecutado": False, "motivo": f"Aún no toca ejecutar (intervalo de {hours} h)"}

    summary = run_due_tasks(db, limit=settings.tasks_per_run)
    log_event(
        db,
        "INFO",
        f"Ejecución programada: {summary['procesadas']} tareas ({summary['ok']} ok, "
        f"{summary['error']} con error, {summary['reintentar']} para reintentar)",
        module="worker",
    )
    store.set_config(db, "last_worker_run", now.isoformat())
    db.commit()
    return {"ejecutado": True, **summary}
