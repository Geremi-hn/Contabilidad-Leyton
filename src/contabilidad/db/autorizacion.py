"""Autenticación, sesiones del proceso y autorización por permisos.

Diseño:
- ``iniciar_sesion`` emite un ``Actor`` inmutable con un token aleatorio registrado en ``_SESIONES``
  (protegido por un lock). No existe un "usuario actual" global: cada llamada protegida recibe su actor.
- ``exigir_permiso`` NUNCA confía en ``actor.rol``: valida el token, la caducidad por inactividad,
  relee el usuario (activo, rol, debe_cambiar_password) en la BD y comprueba la matriz de permisos.
  Cada denegación se escribe en ``auditoria`` y lanza ``PermisoDenegado``.
- Fuerza bruta: 5 fallos -> bloqueo de 5 min, el doble en cada bloqueo sucesivo, con tope de 15 min.
"""

from __future__ import annotations

import logging
import re
import secrets
import sqlite3
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from contabilidad.db.database import DatabaseManager
from contabilidad.domain.exceptions import (
    AutenticacionError,
    CuentaBloqueada,
    PermisoDenegado,
)
from contabilidad.domain.passwords import (
    hash_ficticio,
    hashear_password,
    necesita_rehash,
    validar_politica,
    verificar_password,
)
from contabilidad.domain.permisos import Permiso, Rol, rol_tiene_permiso

_log = logging.getLogger(__name__)

INACTIVIDAD_MAX_SEGUNDOS = 30 * 60
MAX_FALLOS = 5
BLOQUEO_BASE_MIN = 5
BLOQUEO_MAX_MIN = 15
MSG_CREDENCIALES = "Usuario o contraseña incorrectos."
_FORMATO_FECHA = "%Y-%m-%dT%H:%M:%S"
_RE_USUARIO = re.compile(r"^[A-Za-z0-9._-]{3,40}$")
_MAX_ANONIMOS = 1000


@dataclass(frozen=True)
class Actor:
    """Identidad emitida por el login. El rol aquí es solo informativo: se relee siempre de la BD."""

    token: str = field(repr=False)
    usuario_id: int
    usuario: str
    rol: str


@dataclass
class _Sesion:
    usuario_id: int
    usuario: str
    ultimo_uso: float
    filas_creadas: set[int] = field(default_factory=set)


_LOCK = threading.Lock()
_SESIONES: dict[str, _Sesion] = {}
# Intentos fallidos con nombres de usuario inexistentes (para que el bloqueo no delate si el usuario existe).
_FALLOS_ANONIMOS: dict[str, list] = {}  # clave -> [intentos, bloqueos, bloqueado_hasta|None]


def _reloj() -> float:
    return time.monotonic()


def _ahora() -> datetime:
    return datetime.now()


# ---------------------------------------------------------------------------
# Auditoría (escritura de bajo nivel; AuditoriaRepository la reutiliza)
# ---------------------------------------------------------------------------

def insertar_auditoria(
    conn: sqlite3.Connection,
    *,
    usuario_id: int | None,
    usuario: str,
    accion: str,
    objeto: str = "",
    resultado: str = "ok",
    detalle: str = "",
) -> None:
    conn.execute(
        "INSERT INTO auditoria (usuario_id, usuario, accion, objeto, resultado, detalle) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (usuario_id, usuario, accion, objeto, resultado, detalle),
    )


def auditar_en_transaccion(
    conn: sqlite3.Connection,
    actor: Actor,
    accion: str,
    objeto: str = "",
    detalle: str = "",
) -> None:
    """Registra una acción exitosa dentro de la transacción que la ejecuta."""
    insertar_auditoria(
        conn,
        usuario_id=actor.usuario_id,
        usuario=actor.usuario,
        accion=accion,
        objeto=objeto,
        resultado="ok",
        detalle=detalle,
    )


def _auditar(
    db: DatabaseManager,
    *,
    usuario_id: int | None,
    usuario: str,
    accion: str,
    objeto: str = "",
    resultado: str,
    detalle: str = "",
) -> None:
    try:
        with db.conexion() as conn:
            insertar_auditoria(
                conn,
                usuario_id=usuario_id,
                usuario=usuario,
                accion=accion,
                objeto=objeto,
                resultado=resultado,
                detalle=detalle,
            )
    except sqlite3.Error:
        _log.exception("No se pudo escribir en la auditoría (%s)", accion)


# ---------------------------------------------------------------------------
# Validaciones comunes
# ---------------------------------------------------------------------------

def validar_nombre_usuario(usuario: str) -> str:
    """Devuelve el nombre normalizado (sin espacios) o lanza AutenticacionError."""
    nombre = (usuario or "").strip()
    if not _RE_USUARIO.match(nombre):
        raise AutenticacionError(
            "El usuario debe tener entre 3 y 40 caracteres: letras sin tilde, números, punto, guion o guion bajo."
        )
    return nombre


def hay_usuarios(db: DatabaseManager) -> bool:
    with db.conexion() as conn:
        return conn.execute("SELECT 1 FROM usuarios LIMIT 1").fetchone() is not None


# ---------------------------------------------------------------------------
# Sesiones
# ---------------------------------------------------------------------------

def _abrir_sesion(usuario_id: int, usuario: str, rol: str) -> Actor:
    token = secrets.token_urlsafe(32)
    with _LOCK:
        _SESIONES[token] = _Sesion(usuario_id=usuario_id, usuario=usuario, ultimo_uso=_reloj())
    return Actor(token=token, usuario_id=usuario_id, usuario=usuario, rol=rol)


def _resolver(
    db: DatabaseManager, token: str | None, usuario_id: int | None = None
) -> tuple[sqlite3.Row | None, str]:
    """Valida token + caducidad + usuario activo en BD. Devuelve (fila_usuario, motivo_si_falla)."""
    if not token:
        return None, "sin sesión"
    with _LOCK:
        ses = _SESIONES.get(token)
        if ses is None:
            return None, "sesión inexistente o cerrada"
        if usuario_id is not None and ses.usuario_id != usuario_id:
            return None, "token no corresponde al usuario"
        if _reloj() - ses.ultimo_uso > INACTIVIDAD_MAX_SEGUNDOS:
            _SESIONES.pop(token, None)
            return None, "sesión caducada por inactividad"
        uid = ses.usuario_id
    with db.conexion() as conn:
        fila = conn.execute("SELECT * FROM usuarios WHERE id = ?", (uid,)).fetchone()
    if fila is None or not fila["activo"]:
        with _LOCK:
            _SESIONES.pop(token, None)
        return None, "usuario inexistente o desactivado"
    with _LOCK:
        ses = _SESIONES.get(token)
        if ses is None:
            return None, "sesión cerrada"
        ses.ultimo_uso = _reloj()
    return fila, ""


def actor_desde_token(db: DatabaseManager, token: str | None) -> Actor | None:
    """Actor vigente para el token (rol releído de la BD) o None si no es válido."""
    fila, _ = _resolver(db, token)
    if fila is None:
        return None
    return Actor(token=str(token), usuario_id=int(fila["id"]), usuario=fila["usuario"], rol=fila["rol"])


def debe_cambiar_password(db: DatabaseManager, actor: Actor) -> bool:
    fila, _ = _resolver(db, actor.token, actor.usuario_id)
    return bool(fila is not None and fila["debe_cambiar_password"])


def cerrar_sesion(token: str | None, db: DatabaseManager | None = None) -> None:
    """Elimina el token. Si se pasa ``db`` deja constancia 'logout' en la auditoría."""
    if not token:
        return
    with _LOCK:
        ses = _SESIONES.pop(token, None)
    if ses is not None and db is not None:
        _auditar(db, usuario_id=ses.usuario_id, usuario=ses.usuario, accion="logout", resultado="ok")


def revocar_sesiones_usuario(usuario_id: int, *, excepto: str | None = None) -> int:
    """Invalida todas las sesiones de un usuario (p. ej. al desactivarlo o restablecer su contraseña)."""
    with _LOCK:
        tokens = [t for t, s in _SESIONES.items() if s.usuario_id == usuario_id and t != excepto]
        for t in tokens:
            del _SESIONES[t]
    return len(tokens)


def registrar_fila_creada(actor: Actor, historial_id: int) -> None:
    """Anota que esta sesión de login creó la fila del historial (el empleado podrá actualizarla)."""
    with _LOCK:
        ses = _SESIONES.get(actor.token)
        if ses is not None and ses.usuario_id == actor.usuario_id:
            ses.filas_creadas.add(int(historial_id))


def _filas_creadas(actor: Actor) -> frozenset[int]:
    with _LOCK:
        ses = _SESIONES.get(actor.token)
        return frozenset(ses.filas_creadas) if ses is not None else frozenset()


# ---------------------------------------------------------------------------
# Login y bloqueo por fuerza bruta
# ---------------------------------------------------------------------------

def _duracion_bloqueo(bloqueos_previos: int) -> timedelta:
    return timedelta(minutes=min(BLOQUEO_BASE_MIN * (2 ** max(0, bloqueos_previos)), BLOQUEO_MAX_MIN))


def _msg_bloqueo(hasta: datetime) -> str:
    minutos = max(1, int((hasta - _ahora()).total_seconds() // 60) + 1)
    return f"Demasiados intentos fallidos. Inténtelo de nuevo en {minutos} minuto(s)."


def _parsear_fecha(valor: str | None) -> datetime | None:
    if not valor:
        return None
    try:
        return datetime.strptime(valor, _FORMATO_FECHA)
    except ValueError:
        return None


def _fallo_anonimo(clave: str) -> datetime | None:
    """Cuenta un fallo para un usuario inexistente; devuelve el fin del bloqueo si se activó."""
    with _LOCK:
        if clave not in _FALLOS_ANONIMOS and len(_FALLOS_ANONIMOS) >= _MAX_ANONIMOS:
            _FALLOS_ANONIMOS.pop(next(iter(_FALLOS_ANONIMOS)))
        est = _FALLOS_ANONIMOS.setdefault(clave, [0, 0, None])
        est[0] += 1
        if est[0] >= MAX_FALLOS:
            est[2] = _ahora() + _duracion_bloqueo(est[1])
            est[0] = 0
            est[1] += 1
            return est[2]
    return None


def _bloqueo_anonimo(clave: str) -> datetime | None:
    with _LOCK:
        est = _FALLOS_ANONIMOS.get(clave)
        if est and est[2] is not None and est[2] > _ahora():
            return est[2]
    return None


def iniciar_sesion(db: DatabaseManager, usuario: str, password: str) -> Actor:
    """Autentica y devuelve un Actor. Mensaje de error siempre genérico (no revela si el usuario existe)."""
    nombre = (usuario or "").strip()
    password = password or ""
    clave_anonima = nombre.casefold()[:64]
    error: AutenticacionError | None = None
    actor: Actor | None = None

    with db.conexion() as conn:
        fila = conn.execute("SELECT * FROM usuarios WHERE usuario = ?", (nombre,)).fetchone()
        if fila is None:
            hasta = _bloqueo_anonimo(clave_anonima)
            verificar_password(password, hash_ficticio())  # iguala el tiempo de respuesta
            if hasta is None:
                hasta = _fallo_anonimo(clave_anonima)
                error = (
                    CuentaBloqueada(_msg_bloqueo(hasta))
                    if hasta is not None
                    else AutenticacionError(MSG_CREDENCIALES)
                )
            else:
                error = CuentaBloqueada(_msg_bloqueo(hasta))
            # Nunca se guarda lo tecleado: la auditoría es inmutable y podría contener una contraseña
            # escrita por error en el campo de usuario.
            insertar_auditoria(
                conn, usuario_id=None, usuario="", accion="login_fallido",
                resultado="denegado", detalle="usuario desconocido",
            )
        else:
            uid = int(fila["id"])
            bloqueado = _parsear_fecha(fila["bloqueado_hasta"])
            if bloqueado is not None and bloqueado > _ahora():
                verificar_password(password, hash_ficticio())
                error = CuentaBloqueada(_msg_bloqueo(bloqueado))
                insertar_auditoria(
                    conn, usuario_id=uid, usuario=fila["usuario"], accion="login_fallido",
                    resultado="denegado", detalle="cuenta bloqueada",
                )
            else:
                correcto = verificar_password(password, fila["password_hash"])
                if correcto and fila["activo"]:
                    nuevo_hash = (
                        hashear_password(password) if necesita_rehash(fila["password_hash"]) else None
                    )
                    conn.execute(
                        "UPDATE usuarios SET intentos_fallidos = 0, bloqueos = 0, bloqueado_hasta = NULL, "
                        "password_hash = COALESCE(?, password_hash) WHERE id = ?",
                        (nuevo_hash, uid),
                    )
                    insertar_auditoria(
                        conn, usuario_id=uid, usuario=fila["usuario"], accion="login", resultado="ok",
                    )
                    actor = _abrir_sesion(uid, fila["usuario"], fila["rol"])
                else:
                    intentos = int(fila["intentos_fallidos"]) + 1
                    detalle = "contraseña incorrecta" if not correcto else "usuario desactivado"
                    if intentos >= MAX_FALLOS:
                        hasta = _ahora() + _duracion_bloqueo(int(fila["bloqueos"]))
                        conn.execute(
                            "UPDATE usuarios SET intentos_fallidos = 0, bloqueos = bloqueos + 1, "
                            "bloqueado_hasta = ? WHERE id = ?",
                            (hasta.strftime(_FORMATO_FECHA), uid),
                        )
                        error = CuentaBloqueada(_msg_bloqueo(hasta))
                        detalle += "; cuenta bloqueada"
                    else:
                        conn.execute(
                            "UPDATE usuarios SET intentos_fallidos = ? WHERE id = ?", (intentos, uid)
                        )
                        error = AutenticacionError(MSG_CREDENCIALES)
                    insertar_auditoria(
                        conn, usuario_id=uid, usuario=fila["usuario"], accion="login_fallido",
                        resultado="denegado", detalle=detalle,
                    )

    if error is not None:
        raise error
    assert actor is not None
    return actor


def crear_admin_inicial(db: DatabaseManager, usuario: str, password: str) -> Actor:
    """Crea el primer administrador SOLO si la tabla está vacía (INSERT atómico) y abre sesión."""
    nombre = validar_nombre_usuario(usuario)
    validar_politica(password, nombre)
    almacenado = hashear_password(password)
    with db.conexion() as conn:
        cur = conn.execute(
            "INSERT INTO usuarios (usuario, nombre, rol, password_hash, activo, debe_cambiar_password) "
            "SELECT ?, ?, 'admin', ?, 1, 0 WHERE NOT EXISTS (SELECT 1 FROM usuarios)",
            (nombre, nombre, almacenado),
        )
        if cur.rowcount != 1:
            raise AutenticacionError("Ya existe un administrador; use el inicio de sesión.")
        uid = int(cur.lastrowid or 0)
        insertar_auditoria(
            conn, usuario_id=uid, usuario=nombre, accion="usuarios.crear_admin_inicial",
            objeto=f"usuario:{uid}", resultado="ok",
        )
    return _abrir_sesion(uid, nombre, Rol.ADMIN.value)


# ---------------------------------------------------------------------------
# Autorización
# ---------------------------------------------------------------------------

def _denegar(
    db: DatabaseManager, actor: object, permiso: Permiso, objeto: str, motivo: str, mensaje: str
) -> PermisoDenegado:
    uid = actor.usuario_id if isinstance(actor, Actor) else None
    nombre = actor.usuario if isinstance(actor, Actor) else ""
    _auditar(
        db, usuario_id=uid, usuario=nombre, accion=str(permiso), objeto=objeto,
        resultado="denegado", detalle=motivo,
    )
    return PermisoDenegado(mensaje)


def exigir_permiso(
    db: DatabaseManager, actor: Actor | None, permiso: Permiso | str, objeto: str = ""
) -> Actor:
    """Comprueba token, caducidad, usuario activo y permiso del rol LEÍDO DE LA BD. Si falla: audita y lanza."""
    permiso = Permiso(permiso)
    if not isinstance(actor, Actor):
        raise _denegar(db, actor, permiso, objeto, "sin actor", "Debe iniciar sesión para realizar esta acción.")
    fila, motivo = _resolver(db, actor.token, actor.usuario_id)
    if fila is None:
        raise _denegar(
            db, actor, permiso, objeto, motivo,
            "Su sesión no es válida o ha caducado. Inicie sesión de nuevo.",
        )
    if fila["debe_cambiar_password"] and permiso != Permiso.CUENTA_CAMBIAR_PASSWORD:
        raise _denegar(
            db, actor, permiso, objeto, "cambio de contraseña pendiente",
            "Debe cambiar su contraseña antes de continuar.",
        )
    if not rol_tiene_permiso(fila["rol"], permiso):
        raise _denegar(
            db, actor, permiso, objeto, f"rol {fila['rol']} sin permiso",
            "No tiene permiso para realizar esta acción.",
        )
    return Actor(token=actor.token, usuario_id=int(fila["id"]), usuario=fila["usuario"], rol=fila["rol"])


def puede_sobrescribir_historial(db: DatabaseManager, actor: Actor | None, historial_id: int) -> bool:
    """Admin: siempre. Empleado: solo filas creadas en su sesión de login actual."""
    if not isinstance(actor, Actor):
        return False
    fila, _ = _resolver(db, actor.token, actor.usuario_id)
    if fila is None or fila["debe_cambiar_password"]:
        return False
    if not rol_tiene_permiso(fila["rol"], Permiso.HISTORIAL_SOBRESCRIBIR):
        return False
    if fila["rol"] == Rol.ADMIN.value:
        return True
    return int(historial_id) in _filas_creadas(actor)


def exigir_sobrescribir_historial(db: DatabaseManager, actor: Actor | None, historial_id: int) -> Actor:
    """Exige historial.sobrescribir y, para empleados, que la fila sea de su sesión actual."""
    objeto = f"historial:{historial_id}"
    actor_ok = exigir_permiso(db, actor, Permiso.HISTORIAL_SOBRESCRIBIR, objeto)
    if not puede_sobrescribir_historial(db, actor_ok, historial_id):
        raise _denegar(
            db, actor_ok, Permiso.HISTORIAL_SOBRESCRIBIR, objeto, "fila no creada en esta sesión",
            "Solo puede modificar ejercicios creados en su sesión actual; guarde una copia nueva.",
        )
    return actor_ok


# ---------------------------------------------------------------------------
# Operaciones de consola local (CLI / launcher). Quien las ejecuta ya tiene acceso al archivo de la BD.
# ---------------------------------------------------------------------------

def restablecer_password_local(db: DatabaseManager, usuario: str, password: str) -> bool:
    """Fija una contraseña nueva (sin cambio forzado) y resetea el bloqueo. False si el usuario no existe."""
    nombre = (usuario or "").strip()
    validar_politica(password, nombre)
    almacenado = hashear_password(password)
    with db.conexion() as conn:
        fila = conn.execute("SELECT id, usuario FROM usuarios WHERE usuario = ?", (nombre,)).fetchone()
        if fila is None:
            return False
        conn.execute(
            "UPDATE usuarios SET password_hash = ?, debe_cambiar_password = 0, intentos_fallidos = 0, "
            "bloqueos = 0, bloqueado_hasta = NULL, updated_at = datetime('now','localtime') WHERE id = ?",
            (almacenado, fila["id"]),
        )
        insertar_auditoria(
            conn, usuario_id=int(fila["id"]), usuario=fila["usuario"], accion="cli.reset_password",
            objeto=f"usuario:{fila['id']}", resultado="ok", detalle="restablecida desde consola local",
        )
    revocar_sesiones_usuario(int(fila["id"]))
    return True


def crear_admin_local(db: DatabaseManager, usuario: str, password: str) -> int:
    """Crea un administrador activo desde la consola local. Devuelve su id."""
    nombre = validar_nombre_usuario(usuario)
    validar_politica(password, nombre)
    almacenado = hashear_password(password)
    try:
        with db.conexion() as conn:
            cur = conn.execute(
                "INSERT INTO usuarios (usuario, nombre, rol, password_hash, activo, debe_cambiar_password) "
                "VALUES (?, ?, 'admin', ?, 1, 0)",
                (nombre, nombre, almacenado),
            )
            uid = int(cur.lastrowid or 0)
            insertar_auditoria(
                conn, usuario_id=uid, usuario=nombre, accion="cli.crear_admin",
                objeto=f"usuario:{uid}", resultado="ok", detalle="creado desde consola local",
            )
    except sqlite3.IntegrityError as err:
        raise AutenticacionError("Ya existe un usuario con ese nombre.") from err
    return uid
