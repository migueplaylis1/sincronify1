"""Crea todas las tablas en la base de DATABASE_URL.

Normalmente no hace falta: con AUTO_CREATE_TABLES=true (valor por defecto) la app
crea las tablas sola la primera vez que se usa.
"""

import app.models  # noqa: F401 - registra los modelos
from app.db import Base, get_engine


def main() -> None:
    Base.metadata.create_all(get_engine())
    print("Tablas creadas (o ya existentes).")


if __name__ == "__main__":
    main()
