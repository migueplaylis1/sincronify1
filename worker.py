"""Ejecuta las tareas pendientes vencidas desde la terminal o un Cron Job de Render.

Respeta el intervalo configurado en la app (12 h por defecto). Usa --force para ignorarlo.
En Vercel no hace falta: el cron definido en vercel.json llama a /api/cron/run-tasks.
"""

import argparse

from app.db import SessionLocal, ensure_tables
from app.services.scheduler import run_scheduled


def main() -> int:
    parser = argparse.ArgumentParser(description="Ejecuta tareas pendientes de Syncronify")
    parser.add_argument("--force", action="store_true", help="ignora el intervalo configurado")
    args = parser.parse_args()

    ensure_tables()
    with SessionLocal() as db:
        print(run_scheduled(db, force=args.force))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
