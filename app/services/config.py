from sqlalchemy.orm import Session

from ..models import AppConfig


def get_config(db: Session, key: str, default: str | None = None) -> str | None:
    row = db.get(AppConfig, key)
    return row.value if row else default


def set_config(db: Session, key: str, value: str) -> None:
    row = db.get(AppConfig, key)
    if row is None:
        db.add(AppConfig(key=key, value=str(value)))
    else:
        row.value = str(value)
