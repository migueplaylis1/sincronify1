from sqlalchemy.orm import Session

from ..models import LogEntry


def log_event(
    db: Session,
    level: str,
    message: str,
    module: str = "sistema",
    user_id: int | None = None,
) -> None:
    """Agrega un registro a la sesión. Quien llama debe hacer commit."""
    db.add(LogEntry(level=level, message=message[:4000], module=module, user_id=user_id))
