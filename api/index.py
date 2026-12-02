"""Punto de entrada para Vercel: expone la app FastAPI como función serverless.

Si la app no logra arrancar, en lugar del error genérico de Vercel
(FUNCTION_INVOCATION_FAILED) se muestra la causa exacta en /api/health y en cualquier página.
"""

import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

try:
    from app.main import app  # noqa: F401
except Exception as exc:  # noqa: BLE001 - mostramos cualquier fallo de arranque
    _detail = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    print(_detail, file=sys.stderr)  # también queda en los logs de Vercel

    from fastapi import FastAPI
    from fastapi.responses import PlainTextResponse

    app = FastAPI()

    @app.api_route("/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
    def startup_error(path: str = ""):
        return PlainTextResponse(
            "Syncronify no pudo arrancar. Copia este texto y envíalo para revisarlo:\n\n" + _detail,
            status_code=500,
        )
