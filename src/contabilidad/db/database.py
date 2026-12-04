"""Gestor de conexiones SQLite e inicialización del esquema."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from contabilidad.config import RUTA_RECURSOS, obtener_ruta_db

_SCHEMA_LOCAL = Path(__file__).resolve().parent / "schema.sql"
RUTA_SCHEMA_SQL = (
    _SCHEMA_LOCAL
    if _SCHEMA_LOCAL.is_file()
    else RUTA_RECURSOS / "contabilidad" / "db" / "schema.sql"
)


class DatabaseManager:
    """Administra conexiones SQLite e inicializa tablas de forma idempotente."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        self.db_path = Path(db_path) if db_path is not None else obtener_ruta_db()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.inicializar()

    def inicializar(self) -> None:
        """Ejecuta el DDL inicial si las tablas no existen."""
        schema = RUTA_SCHEMA_SQL.read_text(encoding="utf-8")
        with self.conexion() as conn:
            conn.executescript(schema)

    @contextmanager
    def conexion(self) -> Iterator[sqlite3.Connection]:
        """Abre una conexión transaccional con row_factory y la cierra al finalizar."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
