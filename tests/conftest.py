"""Fixtures y helpers comunes de las pruebas (sin puertas traseras en el código de producción)."""

from __future__ import annotations

from pathlib import Path

import pytest

from contabilidad.config import obtener_ruta_db
from contabilidad.db import autorizacion
from contabilidad.db.autorizacion import Actor, crear_admin_inicial, iniciar_sesion
from contabilidad.db.database import DatabaseManager
from contabilidad.db.repositories import UsuarioRepository

PASSWORD_TEST = "Clave-de-prueba-123"
USUARIO_ADMIN_TEST = "admin_test"
USUARIO_EMPLEADO_TEST = "empleado_test"


@pytest.fixture(autouse=True)
def _aislar_datos_y_sesiones(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Evita que cualquier prueba toque la BD/modelos reales y limpia el estado de sesiones del proceso."""
    monkeypatch.setenv("CONTABILIDAD_DB_PATH", str(tmp_path / "default_aislada.db"))
    monkeypatch.setenv("CONTABILIDAD_MODELS_DIR", str(tmp_path / "default_models"))
    autorizacion._SESIONES.clear()
    autorizacion._FALLOS_ANONIMOS.clear()
    yield
    autorizacion._SESIONES.clear()
    autorizacion._FALLOS_ANONIMOS.clear()


def crear_usuarios_y_actor(db: DatabaseManager, rol: str = "admin") -> Actor:
    """Crea (si faltan) un admin y un empleado con los repositorios reales y devuelve el actor logueado de ``rol``."""
    repo = UsuarioRepository(db)
    if repo.contar() == 0:
        cerrar = crear_admin_inicial(db, USUARIO_ADMIN_TEST, PASSWORD_TEST)
        autorizacion.cerrar_sesion(cerrar.token)
    if rol == "empleado":
        with db.conexion() as conn:
            existe = conn.execute(
                "SELECT 1 FROM usuarios WHERE usuario = ?", (USUARIO_EMPLEADO_TEST,)
            ).fetchone()
        if existe is None:
            admin = iniciar_sesion(db, USUARIO_ADMIN_TEST, PASSWORD_TEST)
            repo.crear(
                actor=admin,
                usuario=USUARIO_EMPLEADO_TEST,
                password=PASSWORD_TEST,
                rol="empleado",
                debe_cambiar_password=False,
            )
            autorizacion.cerrar_sesion(admin.token)
        return iniciar_sesion(db, USUARIO_EMPLEADO_TEST, PASSWORD_TEST)
    return iniciar_sesion(db, USUARIO_ADMIN_TEST, PASSWORD_TEST)


def login_apptest(at, tmp_path: Path, rol: str = "admin") -> Actor:
    """Inicia sesión real (repositorio + iniciar_sesion) en la BD temporal y deja el token en el AppTest.

    Debe llamarse ANTES del primer ``at.run()``. AppTest corre en este mismo proceso, así que el token es
    válido para la app. No hay variable de entorno, usuario por defecto ni flag en el código de producción.
    """
    ruta = obtener_ruta_db().resolve()
    assert str(ruta).startswith(str(Path(tmp_path).resolve())), (
        f"La prueba apunta a una BD fuera de tmp_path ({ruta}); establezca CONTABILIDAD_DB_PATH antes."
    )
    actor = crear_usuarios_y_actor(DatabaseManager(ruta), rol)
    at.session_state["auth_token"] = actor.token
    return actor
