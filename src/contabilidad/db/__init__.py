"""Módulo de persistencia SQLite para aprendizaje y versionado."""

from contabilidad.db.database import DatabaseManager
from contabilidad.db.repositories import (
    AprendizajeRepository,
    EjemploAprendizajeDB,
    VersionModeloDB,
)

__all__ = [
    "AprendizajeRepository",
    "DatabaseManager",
    "EjemploAprendizajeDB",
    "VersionModeloDB",
]
