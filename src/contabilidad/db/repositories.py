"""Repositorios CRUD para ejemplos aprendidos y versiones de modelos ML."""

from __future__ import annotations

import json
import sqlite3
from pydantic import BaseModel

from contabilidad.db.database import DatabaseManager


class EjemploAprendizajeDB(BaseModel):
    """Registro persistido en la tabla aprendizaje_ejemplos."""

    id: int
    texto_original: str
    texto_normalizado: str
    tokens_clave: list[str]
    tipo_operacion: str
    plantilla_json: str
    fue_corregido: bool
    peso: float
    activo: bool
    created_at: str


class VersionModeloDB(BaseModel):
    """Registro persistido en la tabla versiones_modelo."""

    id: int
    version_tag: str
    ruta_artefacto: str
    num_ejemplos_total: int
    num_correcciones: int
    accuracy_antes: float
    accuracy_despues: float
    es_activa: bool
    notas: str
    created_at: str


class AprendizajeRepository:
    """Acceso a datos para memoria del usuario y control de versiones del modelo."""

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    @staticmethod
    def _row_a_ejemplo(row: sqlite3.Row) -> EjemploAprendizajeDB:
        return EjemploAprendizajeDB(
            id=int(row["id"]),
            texto_original=row["texto_original"],
            texto_normalizado=row["texto_normalizado"],
            tokens_clave=json.loads(row["tokens_clave"]),
            tipo_operacion=row["tipo_operacion"],
            plantilla_json=row["plantilla_json"],
            fue_corregido=bool(row["fue_corregido"]),
            peso=float(row["peso"]),
            activo=bool(row["activo"]),
            created_at=row["created_at"],
        )

    @staticmethod
    def _row_a_version(row: sqlite3.Row) -> VersionModeloDB:
        return VersionModeloDB(
            id=int(row["id"]),
            version_tag=row["version_tag"],
            ruta_artefacto=row["ruta_artefacto"],
            num_ejemplos_total=int(row["num_ejemplos_total"]),
            num_correcciones=int(row["num_correcciones"]),
            accuracy_antes=float(row["accuracy_antes"]),
            accuracy_despues=float(row["accuracy_despues"]),
            es_activa=bool(row["es_activa"]),
            notas=row["notas"],
            created_at=row["created_at"],
        )

    def guardar_ejemplo(
        self,
        *,
        texto_original: str,
        texto_normalizado: str,
        tokens_clave: list[str],
        tipo_operacion: str,
        plantilla_json: str,
        fue_corregido: bool,
        peso: float,
    ) -> int:
        """Inserta un nuevo ejemplo aprendido y devuelve su ID."""
        with self.db.conexion() as conn:
            cur = conn.execute(
                """
                INSERT INTO aprendizaje_ejemplos (
                    texto_original, texto_normalizado, tokens_clave,
                    tipo_operacion, plantilla_json, fue_corregido, peso, activo
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 1)
                """,
                (
                    texto_original,
                    texto_normalizado,
                    json.dumps(tokens_clave, ensure_ascii=False),
                    tipo_operacion,
                    plantilla_json,
                    1 if fue_corregido else 0,
                    float(peso),
                ),
            )
            assert cur.lastrowid is not None
            return int(cur.lastrowid)

    def listar_ejemplos_activos(self) -> list[EjemploAprendizajeDB]:
        """Lista los ejemplos activos ordenados del más reciente al más antiguo."""
        with self.db.conexion() as conn:
            rows = conn.execute(
                """
                SELECT * FROM aprendizaje_ejemplos
                WHERE activo = 1
                ORDER BY fue_corregido DESC, id DESC
                """
            ).fetchall()
        return [self._row_a_ejemplo(r) for r in rows]

    def desactivar_ejemplos(self) -> int:
        """Desactiva lógicamente todos los ejemplos aprendidos (reset de aprendizaje)."""
        with self.db.conexion() as conn:
            cur = conn.execute("UPDATE aprendizaje_ejemplos SET activo = 0 WHERE activo = 1")
            return cur.rowcount

    def guardar_version(
        self,
        *,
        version_tag: str,
        ruta_artefacto: str,
        num_ejemplos_total: int,
        num_correcciones: int,
        accuracy_antes: float,
        accuracy_despues: float,
        notas: str = "",
        activar: bool = True,
    ) -> VersionModeloDB:
        """Registra una versión de modelo y opcionalmente la marca como activa."""
        with self.db.conexion() as conn:
            if activar:
                conn.execute("UPDATE versiones_modelo SET es_activa = 0")
            conn.execute(
                """
                INSERT INTO versiones_modelo (
                    version_tag, ruta_artefacto, num_ejemplos_total, num_correcciones,
                    accuracy_antes, accuracy_despues, es_activa, notas
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    version_tag,
                    ruta_artefacto,
                    num_ejemplos_total,
                    num_correcciones,
                    accuracy_antes,
                    accuracy_despues,
                    1 if activar else 0,
                    notas,
                ),
            )
            row = conn.execute(
                "SELECT * FROM versiones_modelo WHERE version_tag = ?",
                (version_tag,),
            ).fetchone()
        assert row is not None
        return self._row_a_version(row)

    def listar_versiones(self) -> list[VersionModeloDB]:
        """Lista todas las versiones registradas de la más reciente a la inicial."""
        with self.db.conexion() as conn:
            rows = conn.execute(
                "SELECT * FROM versiones_modelo ORDER BY id DESC"
            ).fetchall()
        return [self._row_a_version(r) for r in rows]

    def obtener_version_activa(self) -> VersionModeloDB | None:
        """Retorna la versión marcada como activa o None si no hay modelos."""
        with self.db.conexion() as conn:
            row = conn.execute(
                "SELECT * FROM versiones_modelo WHERE es_activa = 1 ORDER BY id DESC LIMIT 1"
            ).fetchone()
        return self._row_a_version(row) if row is not None else None

    def activar_version(self, version_tag: str) -> VersionModeloDB:
        """Marca una versión existente como activa para rollback o reset."""
        with self.db.conexion() as conn:
            row = conn.execute(
                "SELECT * FROM versiones_modelo WHERE version_tag = ?",
                (version_tag,),
            ).fetchone()
            if row is None:
                raise ValueError(f"No existe la versión de modelo '{version_tag}'.")
            conn.execute("UPDATE versiones_modelo SET es_activa = 0")
            conn.execute(
                "UPDATE versiones_modelo SET es_activa = 1 WHERE version_tag = ?",
                (version_tag,),
            )
            actualizada = conn.execute(
                "SELECT * FROM versiones_modelo WHERE version_tag = ?",
                (version_tag,),
            ).fetchone()
        assert actualizada is not None
        return self._row_a_version(actualizada)

    def siguiente_version_tag(self) -> str:
        """Calcula el siguiente tag incremental (v000, v001, v002...)."""
        with self.db.conexion() as conn:
            row = conn.execute("SELECT COUNT(*) AS total FROM versiones_modelo").fetchone()
            indice = int(row["total"]) if row is not None else 0
        return f"v{indice:03d}"


class EjercicioHistorialDB(BaseModel):
    """Ejercicio contable completo persistido en el historial local."""

    id: int
    titulo: str
    empresa: str
    periodo: str
    fecha_caso: str
    total_operaciones: int
    activo_final: float
    resultado_ejercicio: float
    sesion_json: str
    created_at: str


class HistorialRepository:
    """CRUD en SQLite para el historial de ejercicios resueltos."""

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    @staticmethod
    def _row_a_ejercicio(row: sqlite3.Row) -> EjercicioHistorialDB:
        return EjercicioHistorialDB(
            id=int(row["id"]),
            titulo=row["titulo"],
            empresa=row["empresa"],
            periodo=row["periodo"],
            fecha_caso=row["fecha_caso"],
            total_operaciones=int(row["total_operaciones"]),
            activo_final=float(row["activo_final"]),
            resultado_ejercicio=float(row["resultado_ejercicio"]),
            sesion_json=row["sesion_json"],
            created_at=row["created_at"],
        )

    def guardar_ejercicio(
        self,
        *,
        titulo: str,
        empresa: str,
        periodo: str,
        fecha_caso: str,
        total_operaciones: int,
        activo_final: float,
        resultado_ejercicio: float,
        sesion_json: str,
        registro_id: int | None = None,
    ) -> int:
        """Inserta o actualiza un ejercicio completo en el historial y devuelve su ID."""
        with self.db.conexion() as conn:
            if registro_id is not None:
                existe = conn.execute(
                    "SELECT id FROM historial_ejercicios WHERE id = ?",
                    (registro_id,),
                ).fetchone()
                if existe is not None:
                    conn.execute(
                        """
                        UPDATE historial_ejercicios
                        SET titulo = ?, empresa = ?, periodo = ?, fecha_caso = ?,
                            total_operaciones = ?, activo_final = ?, resultado_ejercicio = ?,
                            sesion_json = ?, created_at = datetime('now', 'localtime')
                        WHERE id = ?
                        """,
                        (
                            titulo,
                            empresa,
                            periodo,
                            fecha_caso,
                            int(total_operaciones),
                            float(activo_final),
                            float(resultado_ejercicio),
                            sesion_json,
                            int(registro_id),
                        ),
                    )
                    return int(registro_id)

            cur = conn.execute(
                """
                INSERT INTO historial_ejercicios (
                    titulo, empresa, periodo, fecha_caso,
                    total_operaciones, activo_final, resultado_ejercicio, sesion_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    titulo,
                    empresa,
                    periodo,
                    fecha_caso,
                    int(total_operaciones),
                    float(activo_final),
                    float(resultado_ejercicio),
                    sesion_json,
                ),
            )
            assert cur.lastrowid is not None
            return int(cur.lastrowid)

    def listar_ejercicios(self) -> list[EjercicioHistorialDB]:
        """Lista todos los ejercicios guardados del más reciente al más antiguo."""
        with self.db.conexion() as conn:
            rows = conn.execute(
                "SELECT * FROM historial_ejercicios ORDER BY id DESC"
            ).fetchall()
        return [self._row_a_ejercicio(r) for r in rows]

    def obtener_ejercicio(self, ejercicio_id: int) -> EjercicioHistorialDB | None:
        """Devuelve un ejercicio por su ID o None si no existe."""
        with self.db.conexion() as conn:
            row = conn.execute(
                "SELECT * FROM historial_ejercicios WHERE id = ?",
                (ejercicio_id,),
            ).fetchone()
        return self._row_a_ejercicio(row) if row is not None else None

    def eliminar_ejercicio(self, ejercicio_id: int) -> bool:
        """Elimina un ejercicio del historial por ID."""
        with self.db.conexion() as conn:
            cur = conn.execute(
                "DELETE FROM historial_ejercicios WHERE id = ?",
                (ejercicio_id,),
            )
            return cur.rowcount > 0
