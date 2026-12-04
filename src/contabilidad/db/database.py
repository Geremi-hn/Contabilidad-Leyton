"""Gestor de conexiones SQLite e inicialización del esquema."""

from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Iterator

from contabilidad.config import RUTA_RECURSOS, obtener_ruta_db

_SCHEMA_LOCAL = Path(__file__).resolve().parent / "schema.sql"
RUTA_SCHEMA_SQL = (
    _SCHEMA_LOCAL
    if _SCHEMA_LOCAL.is_file()
    else RUTA_RECURSOS / "contabilidad" / "db" / "schema.sql"
)


VERSION_ESQUEMA = 2
# Solo la migración v0 -> v1 respalda: la v1 -> v2 únicamente añade tablas nuevas (tipos_cambio).
VERSION_RESPALDO = 1
_MIGRACION_LOCK = threading.Lock()


class DatabaseManager:
    """Administra conexiones SQLite e inicializa tablas de forma idempotente."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        self.db_path = Path(db_path) if db_path is not None else obtener_ruta_db()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.inicializar()

    def inicializar(self) -> None:
        """Aplica el DDL (idempotente) y gestiona PRAGMA user_version con copia de seguridad previa.

        Si la BD está en user_version < 1 y ya contenía datos, antes de tocar nada se copia con
        sqlite3.Connection.backup() a '<db>.bak-v0-<fecha>'. La migración v1 -> v2 (tabla
        tipos_cambio) no genera copia: solo añade objetos. El DDL solo añade objetos nuevos
        (CREATE ... IF NOT EXISTS), por lo que nunca se pierden filas existentes.
        """
        schema = RUTA_SCHEMA_SQL.read_text(encoding="utf-8")
        with _MIGRACION_LOCK, self.conexion() as conn:
            version = int(conn.execute("PRAGMA user_version").fetchone()[0])
            if version < VERSION_RESPALDO and self._tiene_datos(conn):
                self._respaldar(conn, version)
            conn.executescript(schema)
            if version < VERSION_ESQUEMA:
                conn.execute(f"PRAGMA user_version = {VERSION_ESQUEMA}")

    @staticmethod
    def _tiene_datos(conn: sqlite3.Connection) -> bool:
        tablas = conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
        for t in tablas:
            nombre = str(t[0]).replace('"', '""')
            if conn.execute(f'SELECT 1 FROM "{nombre}" LIMIT 1').fetchone() is not None:
                return True
        return False

    def _respaldar(self, conn: sqlite3.Connection, version: int) -> Path:
        marca = datetime.now().strftime("%Y%m%d-%H%M%S")
        destino = self.db_path.with_name(f"{self.db_path.name}.bak-v{version}-{marca}")
        contador = 1
        while destino.exists():
            destino = self.db_path.with_name(f"{self.db_path.name}.bak-v{version}-{marca}-{contador}")
            contador += 1
        copia = sqlite3.connect(destino)
        try:
            conn.backup(copia)
        finally:
            copia.close()
        return destino

    @contextmanager
    def conexion(self) -> Iterator[sqlite3.Connection]:
        """Abre una conexión transaccional con row_factory y la cierra al finalizar."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
