import hmac

from fastapi import APIRouter, HTTPException, Request

from ..config import get_settings
from ..deps import DB
from ..services.scheduler import run_scheduled

router = APIRouter(prefix="/api/cron", tags=["cron"])
settings = get_settings()


@router.get("/run-tasks")
def cron_run_tasks(request: Request, db: DB):
    """Llamado por el cron de Vercel. Exige la cabecera 'Authorization: Bearer <CRON_SECRET>'."""
    if not settings.cron_secret:
        raise HTTPException(status_code=503, detail="Define CRON_SECRET para activar el cron")
    expected = f"Bearer {settings.cron_secret}"
    received = request.headers.get("authorization", "")
    if not hmac.compare_digest(received.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="No autorizado")
    return run_scheduled(db)
