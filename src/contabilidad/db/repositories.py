"""Repositorios CRUD para ejemplos aprendidos y versiones de modelos ML."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import uuid
from pathlib import Path
from typing import Callable
from decimal import Decimal
from pydantic import BaseModel

from contabilidad.db.autorizacion import (
    Actor,
    auditar_en_transaccion,
    exigir_permiso,
    exigir_sobrescribir_historial,
    insertar_auditoria,
    registrar_fila_creada,
    revocar_sesiones_usuario,
    validar_nombre_usuario,
)
from contabilidad.db.database import DatabaseManager
from contabilidad.domain.exceptions import AutenticacionError, ContabilidadError
from contabilidad.domain.passwords import (
    hashear_password,
    validar_politica,
    verificar_password,
)
from contabilidad.domain.moneda import TipoCambio, validar_moneda, validar_tasa
from contabilidad.domain.permisos import Permiso, Rol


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

    def desactivar_ejemplos(self, *, actor: Actor) -> int:
        """Desactiva lógicamente todos los ejemplos aprendidos (reset de aprendizaje). Requiere ml.reset."""
        actor = exigir_permiso(self.db, actor, Permiso.ML_RESET, "ml:ejemplos")
        with self.db.conexion() as conn:
            cur = conn.execute("UPDATE aprendizaje_ejemplos SET activo = 0 WHERE activo = 1")
            auditar_en_transaccion(
                conn, actor, str(Permiso.ML_RESET), "ml:ejemplos", f"{cur.rowcount} ejemplos desactivados"
            )
            return cur.rowcount

    @staticmethod
    def _insertar_version(
        conn: sqlite3.Connection,
        *,
        version_tag: str,
        ruta_artefacto: str,
        num_ejemplos_total: int,
        num_correcciones: int,
        accuracy_antes: float,
        accuracy_despues: float,
        notas: str,
        activar: bool,
        actor: Actor | None,
    ) -> sqlite3.Row:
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
            "SELECT * FROM versiones_modelo WHERE version_tag = ?", (version_tag,)
        ).fetchone()
        if actor is not None:
            auditar_en_transaccion(
                conn, actor, str(Permiso.ML_APRENDER), f"ml:{version_tag}", notas[:200]
            )
        assert row is not None
        return row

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
        actor: Actor | None = None,
    ) -> VersionModeloDB:
        """Registra una versión de modelo ya existente en disco. Requiere ml.aprender (actor obligatorio).

        Solo inserta (las versiones previas quedan intactas) y audita en la misma transacción.
        """
        actor = exigir_permiso(self.db, actor, Permiso.ML_APRENDER, f"ml:{version_tag}")
        with self.db.conexion() as conn:
            row = self._insertar_version(
                conn, version_tag=version_tag, ruta_artefacto=ruta_artefacto,
                num_ejemplos_total=num_ejemplos_total, num_correcciones=num_correcciones,
                accuracy_antes=accuracy_antes, accuracy_despues=accuracy_despues,
                notas=notas, activar=activar, actor=actor,
            )
        return self._row_a_version(row)

    def reservar_y_guardar_version(
        self,
        *,
        models_dir: Path,
        escribir_artefacto: Callable[[Path], None],
        num_ejemplos_total: int,
        num_correcciones: int,
        accuracy_antes: float,
        accuracy_despues: float,
        notas: str = "",
        activar: bool = True,
        actor: Actor | None = None,
    ) -> VersionModeloDB:
        """Asigna el tag, escribe el artefacto y registra la versión de forma atómica. Requiere ml.aprender."""
        actor = exigir_permiso(self.db, actor, Permiso.ML_APRENDER, "ml:nueva_version")
        return self._reservar_y_guardar_version(
            models_dir=models_dir, escribir_artefacto=escribir_artefacto,
            num_ejemplos_total=num_ejemplos_total, num_correcciones=num_correcciones,
            accuracy_antes=accuracy_antes, accuracy_despues=accuracy_despues,
            notas=notas, activar=activar, actor=actor,
        )

    def _reservar_y_guardar_version(
        self,
        *,
        models_dir: Path,
        escribir_artefacto: Callable[[Path], None],
        num_ejemplos_total: int,
        num_correcciones: int,
        accuracy_antes: float,
        accuracy_despues: float,
        notas: str,
        activar: bool,
        actor: Actor | None,
    ) -> VersionModeloDB:
        """Núcleo interno (sin comprobación de permisos; el bootstrap v000 lo usa sin sesión).

        Dentro de ``BEGIN IMMEDIATE`` (un solo escritor a la vez, también entre procesos):
        1. tag = MAX(parte numérica)+1, saltando cualquier ``modelo_vNNN.joblib`` ya existente en disco;
        2. el modelo se escribe en un temporal;
        3. se inserta la fila;
        4. el temporal se mueve con ``os.replace`` al nombre definitivo (nunca existe antes);
        5. commit. Si algo falla se hace rollback y se borra el temporal.
        """
        models_dir = Path(models_dir)
        models_dir.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db.db_path, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        tmp: Path | None = None
        try:
            conn.execute("BEGIN IMMEDIATE")
            indice = self._indice_siguiente(conn)
            while (models_dir / f"modelo_v{indice:03d}.joblib").exists():
                indice += 1
            tag = f"v{indice:03d}"
            destino = models_dir / f"modelo_{tag}.joblib"
            tmp = models_dir / f".{destino.name}.{uuid.uuid4().hex}.tmp"
            escribir_artefacto(tmp)
            row = self._insertar_version(
                conn, version_tag=tag, ruta_artefacto=str(destino),
                num_ejemplos_total=num_ejemplos_total, num_correcciones=num_correcciones,
                accuracy_antes=accuracy_antes, accuracy_despues=accuracy_despues,
                notas=notas, activar=activar, actor=actor,
            )
            if destino.exists():  # no debería ocurrir bajo el candado; nunca se sobrescribe
                raise FileExistsError(f"El artefacto {destino.name} ya existe; no se sobrescribe.")
            os.replace(tmp, destino)
            tmp = None
            conn.commit()
        except BaseException:
            try:
                conn.rollback()
            finally:
                if tmp is not None:
                    try:
                        tmp.unlink()
                    except OSError:
                        pass
            raise
        finally:
            conn.close()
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

    @staticmethod
    def _activar_en_conn(conn: sqlite3.Connection, version_tag: str) -> sqlite3.Row:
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
        return actualizada

    def activar_version(self, version_tag: str, *, actor: Actor) -> VersionModeloDB:
        """Marca una versión existente como activa (rollback). Requiere ml.restaurar_version."""
        objeto = f"ml:{version_tag}"
        actor = exigir_permiso(self.db, actor, Permiso.ML_RESTAURAR_VERSION, objeto)
        with self.db.conexion() as conn:
            fila = self._activar_en_conn(conn, version_tag)
            auditar_en_transaccion(conn, actor, str(Permiso.ML_RESTAURAR_VERSION), objeto)
        return self._row_a_version(fila)

    def _activar_version_interno(self, version_tag: str, *, actor: Actor) -> VersionModeloDB:
        """Activación solo para el flujo de reset: vuelve a exigir ml.reset (token + BD) y audita."""
        actor = exigir_permiso(self.db, actor, Permiso.ML_RESET, f"ml:{version_tag}")
        with self.db.conexion() as conn:
            fila = self._activar_en_conn(conn, version_tag)
            auditar_en_transaccion(conn, actor, str(Permiso.ML_RESET), f"ml:{version_tag}", "reset a versión base")
        return self._row_a_version(fila)

    @staticmethod
    def _indice_siguiente(conn: sqlite3.Connection) -> int:
        """MAX(parte numérica de 'vNNN')+1 (0 si no hay versiones). No usa COUNT(*)."""
        maximo = -1
        for (tag,) in conn.execute("SELECT version_tag FROM versiones_modelo").fetchall():
            m = re.fullmatch(r"v(\d+)", str(tag))
            if m:
                maximo = max(maximo, int(m.group(1)))
        return maximo + 1

    def siguiente_version_tag(self) -> str:
        """Siguiente tag orientativo (v000, v001...). La asignación real y atómica la hace
        ``reservar_y_guardar_version``."""
        with self.db.conexion() as conn:
            return f"v{self._indice_siguiente(conn):03d}"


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
        actor: Actor | None = None,
    ) -> int:
        """Inserta o actualiza un ejercicio del historial y devuelve su ID.

        El actor es siempre obligatorio y toda inserción queda auditada. Con ``registro_id`` (UPDATE): requiere historial.sobrescribir y, si es
        empleado, que la fila haya sido creada en su sesión de login actual. Un INSERT requiere
        historial.crear y registra la fila como creada por esa sesión.
        """
        if registro_id is not None:
            actor = exigir_sobrescribir_historial(self.db, actor, int(registro_id))
        else:
            actor = exigir_permiso(self.db, actor, Permiso.HISTORIAL_CREAR, "historial:nuevo")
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
                    auditar_en_transaccion(
                        conn, actor, str(Permiso.HISTORIAL_SOBRESCRIBIR), f"historial:{registro_id}"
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
            nuevo_id = int(cur.lastrowid)
            auditar_en_transaccion(
                conn, actor, str(Permiso.HISTORIAL_CREAR), f"historial:{nuevo_id}"
            )
        registrar_fila_creada(actor, nuevo_id)
        return nuevo_id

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

    def eliminar_ejercicio(self, ejercicio_id: int, *, actor: Actor) -> bool:
        """Elimina un ejercicio del historial por ID. Requiere historial.eliminar (solo admin)."""
        objeto = f"historial:{ejercicio_id}"
        actor = exigir_permiso(self.db, actor, Permiso.HISTORIAL_ELIMINAR, objeto)
        with self.db.conexion() as conn:
            cur = conn.execute(
                "DELETE FROM historial_ejercicios WHERE id = ?",
                (ejercicio_id,),
            )
            auditar_en_transaccion(
                conn, actor, str(Permiso.HISTORIAL_ELIMINAR), objeto,
                "eliminado" if cur.rowcount > 0 else "no existía",
            )
            return cur.rowcount > 0


# ---------------------------------------------------------------------------
# Usuarios y auditoría
# ---------------------------------------------------------------------------

class UsuarioDB(BaseModel):
    """Usuario persistido (nunca incluye el hash de la contraseña)."""

    id: int
    usuario: str
    nombre: str
    rol: str
    activo: bool
    debe_cambiar_password: bool
    bloqueado_hasta: str | None
    created_at: str


class AuditoriaDB(BaseModel):
    id: int
    fecha: str
    usuario_id: int | None
    usuario: str
    accion: str
    objeto: str
    resultado: str
    detalle: str


class UsuarioRepository:
    """Gestión de usuarios. Toda escritura exige un actor autorizado; no existe borrado."""

    _COLUMNAS = "id, usuario, nombre, rol, activo, debe_cambiar_password, bloqueado_hasta, created_at"

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    @staticmethod
    def _row_a_usuario(row: sqlite3.Row) -> UsuarioDB:
        return UsuarioDB(
            id=int(row["id"]),
            usuario=row["usuario"],
            nombre=row["nombre"],
            rol=row["rol"],
            activo=bool(row["activo"]),
            debe_cambiar_password=bool(row["debe_cambiar_password"]),
            bloqueado_hasta=row["bloqueado_hasta"],
            created_at=row["created_at"],
        )

    # --- lectura (la UI de administración la protege con usuarios.administrar) ---

    def contar(self) -> int:
        with self.db.conexion() as conn:
            return int(conn.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0])

    def contar_admins_activos(self) -> int:
        with self.db.conexion() as conn:
            return int(
                conn.execute(
                    "SELECT COUNT(*) FROM usuarios WHERE rol = 'admin' AND activo = 1"
                ).fetchone()[0]
            )

    def listar(self, *, actor: Actor) -> list[UsuarioDB]:
        exigir_permiso(self.db, actor, Permiso.USUARIOS_ADMINISTRAR, "usuarios")
        with self.db.conexion() as conn:
            rows = conn.execute(f"SELECT {self._COLUMNAS} FROM usuarios ORDER BY id").fetchall()
        return [self._row_a_usuario(r) for r in rows]

    def obtener(self, usuario_id: int) -> UsuarioDB | None:
        with self.db.conexion() as conn:
            row = conn.execute(
                f"SELECT {self._COLUMNAS} FROM usuarios WHERE id = ?", (usuario_id,)
            ).fetchone()
        return self._row_a_usuario(row) if row is not None else None

    # --- escritura ---

    def _ejecutar_cambio(self, actor: Actor, accion: Permiso, objeto: str, detalle: str, sql: str, params: tuple) -> None:
        try:
            with self.db.conexion() as conn:
                cur = conn.execute(sql, params)
                if cur.rowcount != 1:
                    raise ContabilidadError("El usuario indicado no existe.")
                auditar_en_transaccion(conn, actor, str(accion), objeto, detalle)
        except sqlite3.IntegrityError as err:
            # Trigger 'Debe existir al menos un administrador activo' u otra restricción.
            raise ContabilidadError(str(err)) from err

    def crear(
        self,
        *,
        actor: Actor,
        usuario: str,
        password: str,
        rol: str | Rol = Rol.EMPLEADO,
        nombre: str = "",
        debe_cambiar_password: bool = True,
    ) -> int:
        """Crea un usuario con contraseña temporal (por defecto obliga a cambiarla al entrar)."""
        actor = exigir_permiso(self.db, actor, Permiso.USUARIOS_ADMINISTRAR, "usuarios")
        nombre_usuario = validar_nombre_usuario(usuario)
        validar_politica(password, nombre_usuario)
        try:
            rol_v = Rol(rol).value
        except ValueError as err:
            raise ContabilidadError(f"Rol no válido: {rol}") from err
        almacenado = hashear_password(password)
        try:
            with self.db.conexion() as conn:
                cur = conn.execute(
                    "INSERT INTO usuarios (usuario, nombre, rol, password_hash, activo, debe_cambiar_password) "
                    "VALUES (?, ?, ?, ?, 1, ?)",
                    (nombre_usuario, (nombre or nombre_usuario).strip(), rol_v, almacenado,
                     1 if debe_cambiar_password else 0),
                )
                uid = int(cur.lastrowid or 0)
                auditar_en_transaccion(
                    conn, actor, "usuarios.crear", f"usuario:{uid}", f"{nombre_usuario} ({rol_v})"
                )
        except sqlite3.IntegrityError as err:
            raise ContabilidadError("Ya existe un usuario con ese nombre.") from err
        return uid

    def cambiar_rol(self, *, actor: Actor, usuario_id: int, rol: str | Rol) -> None:
        actor = exigir_permiso(self.db, actor, Permiso.USUARIOS_ADMINISTRAR, f"usuario:{usuario_id}")
        try:
            rol_v = Rol(rol).value
        except ValueError as err:
            raise ContabilidadError(f"Rol no válido: {rol}") from err
        self._ejecutar_cambio(
            actor, Permiso.USUARIOS_ADMINISTRAR, f"usuario:{usuario_id}", f"rol -> {rol_v}",
            "UPDATE usuarios SET rol = ?, updated_at = datetime('now','localtime') WHERE id = ?",
            (rol_v, usuario_id),
        )
        revocar_sesiones_usuario(usuario_id)

    def _fijar_activo(self, actor: Actor, usuario_id: int, activo: bool) -> None:
        actor = exigir_permiso(self.db, actor, Permiso.USUARIOS_ADMINISTRAR, f"usuario:{usuario_id}")
        self._ejecutar_cambio(
            actor, Permiso.USUARIOS_ADMINISTRAR, f"usuario:{usuario_id}",
            "activado" if activo else "desactivado",
            "UPDATE usuarios SET activo = ?, updated_at = datetime('now','localtime') WHERE id = ?",
            (1 if activo else 0, usuario_id),
        )
        if not activo:
            revocar_sesiones_usuario(usuario_id)

    def activar(self, *, actor: Actor, usuario_id: int) -> None:
        self._fijar_activo(actor, usuario_id, True)

    def desactivar(self, *, actor: Actor, usuario_id: int) -> None:
        self._fijar_activo(actor, usuario_id, False)

    def restablecer_password(self, *, actor: Actor, usuario_id: int, password_temporal: str) -> None:
        """El administrador fija una contraseña temporal; el usuario deberá cambiarla al entrar."""
        actor = exigir_permiso(self.db, actor, Permiso.USUARIOS_ADMINISTRAR, f"usuario:{usuario_id}")
        destino = self.obtener(usuario_id)
        if destino is None:
            raise ContabilidadError("El usuario indicado no existe.")
        validar_politica(password_temporal, destino.usuario)
        self._ejecutar_cambio(
            actor, Permiso.USUARIOS_ADMINISTRAR, f"usuario:{usuario_id}", "contraseña restablecida",
            "UPDATE usuarios SET password_hash = ?, debe_cambiar_password = 1, intentos_fallidos = 0, "
            "bloqueos = 0, bloqueado_hasta = NULL, updated_at = datetime('now','localtime') WHERE id = ?",
            (hashear_password(password_temporal), usuario_id),
        )
        revocar_sesiones_usuario(usuario_id)

    def cambiar_propia_password(self, *, actor: Actor, actual: str, nueva: str) -> None:
        """Cambio de la propia contraseña (también al cumplir el cambio forzado)."""
        actor = exigir_permiso(self.db, actor, Permiso.CUENTA_CAMBIAR_PASSWORD, f"usuario:{actor.usuario_id}")
        with self.db.conexion() as conn:
            fila = conn.execute(
                "SELECT usuario, password_hash FROM usuarios WHERE id = ?", (actor.usuario_id,)
            ).fetchone()
        if fila is None or not verificar_password(actual or "", fila["password_hash"]):
            raise AutenticacionError("La contraseña actual no es correcta.")
        validar_politica(nueva, fila["usuario"])
        if nueva == actual:
            raise AutenticacionError("La nueva contraseña debe ser distinta de la actual.")
        self._ejecutar_cambio(
            actor, Permiso.CUENTA_CAMBIAR_PASSWORD, f"usuario:{actor.usuario_id}", "contraseña propia cambiada",
            "UPDATE usuarios SET password_hash = ?, debe_cambiar_password = 0, "
            "updated_at = datetime('now','localtime') WHERE id = ?",
            (hashear_password(nueva), actor.usuario_id),
        )
        revocar_sesiones_usuario(actor.usuario_id, excepto=actor.token)


class AuditoriaRepository:
    """Registro de auditoría de solo inserción (los triggers impiden UPDATE/DELETE)."""

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    def _registrar_interno(
        self,
        *,
        actor: Actor | None,
        accion: str,
        objeto: str = "",
        resultado: str = "ok",
        detalle: str = "",
    ) -> None:
        with self.db.conexion() as conn:
            insertar_auditoria(
                conn,
                usuario_id=actor.usuario_id if actor is not None else None,
                usuario=actor.usuario if actor is not None else "",
                accion=accion,
                objeto=objeto,
                resultado=resultado,
                detalle=detalle,
            )

    def listar(self, *, actor: Actor, limite: int = 200) -> list[AuditoriaDB]:
        exigir_permiso(self.db, actor, Permiso.AUDITORIA_CONSULTAR, "auditoria")
        with self.db.conexion() as conn:
            rows = conn.execute(
                "SELECT * FROM auditoria ORDER BY id DESC LIMIT ?", (int(limite),)
            ).fetchall()
        return [AuditoriaDB(**{k: r[k] for k in r.keys()}) for r in rows]


# ---------------------------------------------------------------------------
# Tipo de cambio
# ---------------------------------------------------------------------------

class TipoCambioRepository:
    """Historial inmutable de tipos de cambio (soles por 1 unidad). Vigente = mayor id por moneda."""

    _SELECT = (
        "SELECT t.id, t.moneda, t.tasa, t.fecha_registro, t.nota, COALESCE(u.usuario, '') AS autor "
        "FROM tipos_cambio t LEFT JOIN usuarios u ON u.id = t.registrado_por "
    )

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    @staticmethod
    def _row_a_tc(row: sqlite3.Row) -> TipoCambio:
        return TipoCambio(
            moneda=row["moneda"],
            tasa=Decimal(row["tasa"]),
            fecha_registro=row["fecha_registro"],
            registrado_por=row["autor"],
            id=int(row["id"]),
            nota=row["nota"],
        )

    def registrar(self, *, actor: Actor, moneda: str, tasa: Decimal, nota: str = "") -> TipoCambio:
        """Registra una nueva tasa. Requiere tc.modificar (solo admin); la validación ocurre tras autorizar."""
        objeto = f"tc:{str(moneda).strip().upper()}"
        actor = exigir_permiso(self.db, actor, Permiso.TC_MODIFICAR, objeto)
        codigo = validar_moneda(moneda)
        valor = validar_tasa(tasa)
        with self.db.conexion() as conn:
            cur = conn.execute(
                "INSERT INTO tipos_cambio (moneda, tasa, registrado_por, nota) VALUES (?, ?, ?, ?)",
                (codigo, format(valor, "f"), actor.usuario_id, (nota or "").strip()),
            )
            auditar_en_transaccion(
                conn, actor, str(Permiso.TC_MODIFICAR), f"tc:{codigo}", f"tasa={format(valor, 'f')}"
            )
            row = conn.execute(self._SELECT + "WHERE t.id = ?", (cur.lastrowid,)).fetchone()
        return self._row_a_tc(row)

    def vigente(self, moneda: str, *, actor: Actor) -> TipoCambio | None:
        exigir_permiso(self.db, actor, Permiso.TC_CONSULTAR, f"tc:{moneda}")
        with self.db.conexion() as conn:
            row = conn.execute(
                self._SELECT + "WHERE t.moneda = ? ORDER BY t.id DESC LIMIT 1", (str(moneda).upper(),)
            ).fetchone()
        return self._row_a_tc(row) if row is not None else None

    def vigentes(self, *, actor: Actor) -> dict[str, TipoCambio]:
        exigir_permiso(self.db, actor, Permiso.TC_CONSULTAR, "tc:*")
        with self.db.conexion() as conn:
            rows = conn.execute(
                self._SELECT
                + "WHERE t.id IN (SELECT MAX(id) FROM tipos_cambio GROUP BY moneda) ORDER BY t.moneda"
            ).fetchall()
        return {r["moneda"]: self._row_a_tc(r) for r in rows}

    def historial(self, moneda: str | None = None, *, actor: Actor, limite: int = 200) -> list[TipoCambio]:
        """Historial (más reciente primero) de una moneda o, con ``moneda=None``, de todas."""
        exigir_permiso(self.db, actor, Permiso.TC_CONSULTAR, f"tc:{moneda or '*'}")
        sql = self._SELECT
        params: list = []
        if moneda is not None:
            sql += "WHERE t.moneda = ? "
            params.append(str(moneda).upper())
        sql += "ORDER BY t.id DESC LIMIT ?"
        params.append(int(limite))
        with self.db.conexion() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._row_a_tc(r) for r in rows]
