from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from ..config import get_settings
from ..deps import DB, CurrentUser
from ..models import LogEntry, User

router = APIRouter(prefix="/api/logs", tags=["logs"])


@router.get("")
def list_logs(
    user: CurrentUser,
    db: DB,
    month: str | None = None,
    level: str | None = None,
    limit: int = 500,
):
    tz = ZoneInfo(get_settings().app_timezone)
    stmt = (
        select(LogEntry, User.name)
        .outerjoin(User, User.id == LogEntry.user_id)
        .order_by(LogEntry.created_at.desc(), LogEntry.id.desc())
        .limit(min(max(limit, 1), 2000))
    )
    if month:
        try:
            year, mon = (int(part) for part in month.split("-"))
            start = datetime(year, mon, 1, tzinfo=tz)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Mes inválido, usa el formato AAAA-MM") from exc
        end = datetime(year + (mon == 12), mon % 12 + 1, 1, tzinfo=tz)
        stmt = stmt.where(LogEntry.created_at >= start, LogEntry.created_at < end)
    if level:
        stmt = stmt.where(LogEntry.level == level.upper())

    rows = db.execute(stmt).all()
    return [
        {
            "id": log.id,
            "level": log.level,
            "usuario": name or "Sistema",
            "module": log.module,
            "message": log.message,
            "created_at": log.created_at.isoformat(),
        }
        for log, name in rows
    ]
