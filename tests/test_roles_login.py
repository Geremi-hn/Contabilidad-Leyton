"""Pruebas del Cambio B: login, roles, permisos en lógica y UI, auditoría y migración."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from conftest import (
    PASSWORD_TEST,
    USUARIO_ADMIN_TEST,
    USUARIO_EMPLEADO_TEST,
    crear_usuarios_y_actor,
    login_apptest,
)
from contabilidad.db import autorizacion
from contabilidad.db.autorizacion import (
    Actor,
    actor_desde_token,
    cerrar_sesion,
    crear_admin_inicial,
    exigir_permiso,
    iniciar_sesion,
)
from contabilidad.db.database import DatabaseManager
from contabilidad.db.repositories import (
    AprendizajeRepository,
    AuditoriaRepository,
    HistorialRepository,
    UsuarioRepository,
)
from contabilidad.domain import LineaAsiento
from contabilidad.domain.exceptions import (
    AutenticacionError,
    ContabilidadError,
    CuentaBloqueada,
    PermisoDenegado,
)
from contabilidad.domain.passwords import (
    ITERACIONES,
    hashear_password,
    necesita_rehash,
    validar_politica,
    verificar_password,
)
from contabilidad.domain.permisos import MATRIZ, Permiso, Rol, rol_tiene_permiso
from contabilidad.engine import crear_asiento_manual
from contabilidad.ml import MotorAprendizajeHibrido
from contabilidad.nlp import TipoOperacion

RUTA_APP = Path(__file__).resolve().parents[1] / "app.py"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _db(tmp_path: Path) -> DatabaseManager:
    return DatabaseManager(tmp_path / "roles.db")


def _filas_historial(db: DatabaseManager) -> list[sqlite3.Row]:
    with db.conexion() as conn:
        return conn.execute("SELECT * FROM historial_ejercicios ORDER BY id").fetchall()


def _auditoria(db: DatabaseManager, accion: str, resultado: str | None = None) -> list[sqlite3.Row]:
    with db.conexion() as conn:
        q, p = "SELECT * FROM auditoria WHERE accion = ?", [accion]
        if resultado:
            q += " AND resultado = ?"
            p.append(resultado)
        return conn.execute(q, p).fetchall()


def _guardar_historial(db: DatabaseManager, actor: Actor, titulo: str = "Caso base") -> int:
    return HistorialRepository(db).guardar_ejercicio(
        titulo=titulo, empresa="X", periodo="2026", fecha_caso="31/12/2026",
        total_operaciones=1, activo_final=10.0, resultado_ejercicio=1.0,
        sesion_json="{}", actor=actor,
    )


# ---------------------------------------------------------------------------
# Matriz, contraseñas
# ---------------------------------------------------------------------------

def test_matriz_de_permisos_admin_y_empleado():
    for permiso in (
        Permiso.HISTORIAL_ELIMINAR, Permiso.ML_RESTAURAR_VERSION, Permiso.ML_RESET,
        Permiso.USUARIOS_ADMINISTRAR, Permiso.AUDITORIA_CONSULTAR,
    ):
        assert rol_tiene_permiso(Rol.ADMIN, permiso)
        assert not rol_tiene_permiso(Rol.EMPLEADO, permiso)
    for permiso in (Permiso.CASO_REGISTRAR, Permiso.HISTORIAL_CREAR, Permiso.ML_APRENDER):
        assert rol_tiene_permiso("empleado", permiso)
    assert not rol_tiene_permiso(None, Permiso.CASO_REGISTRAR)
    assert not rol_tiene_permiso("superadmin", Permiso.CASO_REGISTRAR)
    assert set(MATRIZ) == set(Permiso)


def test_formato_hash_verificacion_y_rehash():
    h = hashear_password("una-clave-larga-1")
    algoritmo, iteraciones, _sal, _digest = h.split("$")
    assert algoritmo == "pbkdf2_sha256" and int(iteraciones) == ITERACIONES == 600_000
    assert hashear_password("una-clave-larga-1") != h  # sal aleatoria
    assert verificar_password("una-clave-larga-1", h)
    assert not verificar_password("otra-clave-larga", h)
    assert not verificar_password("x", "basura") and not verificar_password("x", "")
    assert not necesita_rehash(h)
    assert necesita_rehash(hashear_password("una-clave-larga-1", iteraciones=1000))


def test_politica_de_contrasenas():
    with pytest.raises(AutenticacionError):
        validar_politica("corta", "ana")
    with pytest.raises(AutenticacionError):
        validar_politica("x" * 129, "ana")
    with pytest.raises(AutenticacionError):
        validar_politica("anaanaanaana", "AnaAnaAnaAna")
    validar_politica("una-clave-larga-1", "ana")


def test_login_rehashea_si_las_iteraciones_son_menores(tmp_path: Path):
    db = _db(tmp_path)
    crear_usuarios_y_actor(db, "admin")
    viejo = hashear_password(PASSWORD_TEST, iteraciones=1000)
    with db.conexion() as conn:
        conn.execute("UPDATE usuarios SET password_hash = ?", (viejo,))
    iniciar_sesion(db, USUARIO_ADMIN_TEST, PASSWORD_TEST)
    with db.conexion() as conn:
        nuevo = conn.execute("SELECT password_hash FROM usuarios").fetchone()[0]
    assert nuevo != viejo and nuevo.split("$")[1] == str(ITERACIONES)
    assert verificar_password(PASSWORD_TEST, nuevo)


# ---------------------------------------------------------------------------
# Primer admin, login, bloqueo
# ---------------------------------------------------------------------------

def test_admin_inicial_solo_con_tabla_vacia(tmp_path: Path):
    db = _db(tmp_path)
    actor = crear_admin_inicial(db, "jefe", "clave-muy-larga-1")
    assert actor.rol == "admin" and actor_desde_token(db, actor.token) is not None
    with pytest.raises(AutenticacionError):
        crear_admin_inicial(db, "otro", "clave-muy-larga-2")
    assert UsuarioRepository(db).contar() == 1


def test_bloqueo_tras_5_fallos_y_mensaje_generico(tmp_path: Path):
    db = _db(tmp_path)
    crear_usuarios_y_actor(db, "admin")
    # Mensaje idéntico para usuario existente con mala clave y usuario inexistente
    with pytest.raises(AutenticacionError) as e1:
        iniciar_sesion(db, USUARIO_ADMIN_TEST, "mala-clave-000")
    with pytest.raises(AutenticacionError) as e2:
        iniciar_sesion(db, "no_existe", "mala-clave-000")
    assert str(e1.value) == str(e2.value) == "Usuario o contraseña incorrectos."
    for _ in range(3):
        with pytest.raises(AutenticacionError):
            iniciar_sesion(db, USUARIO_ADMIN_TEST, "mala-clave-000")
    # 5.º fallo: se bloquea
    with pytest.raises(CuentaBloqueada):
        iniciar_sesion(db, USUARIO_ADMIN_TEST, "mala-clave-000")
    # Con la clave correcta sigue bloqueada
    with pytest.raises(CuentaBloqueada):
        iniciar_sesion(db, USUARIO_ADMIN_TEST, PASSWORD_TEST)
    assert len(_auditoria(db, "login_fallido", "denegado")) >= 6
    # Un usuario inexistente también se bloquea (no delata si existe)
    for _ in range(3):
        with pytest.raises(AutenticacionError):
            iniciar_sesion(db, "no_existe", "mala-clave-000")
    with pytest.raises(CuentaBloqueada):
        iniciar_sesion(db, "no_existe", "mala-clave-000")


def test_bloqueo_expira_y_duplica(tmp_path: Path):
    db = _db(tmp_path)
    crear_usuarios_y_actor(db, "admin")
    for _ in range(5):
        with pytest.raises(AutenticacionError):
            iniciar_sesion(db, USUARIO_ADMIN_TEST, "mala-clave-000")
    with db.conexion() as conn:
        fila = conn.execute("SELECT bloqueos, bloqueado_hasta FROM usuarios").fetchone()
        assert fila["bloqueos"] == 1
        conn.execute("UPDATE usuarios SET bloqueado_hasta = '2000-01-01T00:00:00'")
    # Expirado: entra y se reinician los contadores
    assert iniciar_sesion(db, USUARIO_ADMIN_TEST, PASSWORD_TEST).rol == "admin"
    with db.conexion() as conn:
        fila = conn.execute("SELECT bloqueos, intentos_fallidos, bloqueado_hasta FROM usuarios").fetchone()
    assert (fila["bloqueos"], fila["intentos_fallidos"], fila["bloqueado_hasta"]) == (0, 0, None)
    assert autorizacion._duracion_bloqueo(0).total_seconds() == 300
    assert autorizacion._duracion_bloqueo(1).total_seconds() == 600
    assert autorizacion._duracion_bloqueo(10).total_seconds() == 900  # tope 15 min


# ---------------------------------------------------------------------------
# Tokens
# ---------------------------------------------------------------------------

def test_token_invalido_tras_logout_desactivacion_y_caducidad(tmp_path: Path, monkeypatch):
    db = _db(tmp_path)
    admin = crear_usuarios_y_actor(db, "admin")
    emp = crear_usuarios_y_actor(db, "empleado")
    assert actor_desde_token(db, emp.token) is not None

    # Logout
    cerrar_sesion(emp.token, db)
    assert actor_desde_token(db, emp.token) is None
    with pytest.raises(PermisoDenegado):
        exigir_permiso(db, emp, Permiso.CASO_REGISTRAR)
    assert _auditoria(db, "logout")

    # Usuario desactivado: su token deja de valer (se relee la BD)
    emp2 = iniciar_sesion(db, USUARIO_EMPLEADO_TEST, PASSWORD_TEST)
    with db.conexion() as conn:  # desactivado por fuera, sin pasar por revocar_sesiones_usuario
        conn.execute("UPDATE usuarios SET activo = 0 WHERE usuario = ?", (USUARIO_EMPLEADO_TEST,))
    assert actor_desde_token(db, emp2.token) is None
    with pytest.raises(PermisoDenegado):
        exigir_permiso(db, emp2, Permiso.CASO_REGISTRAR)
    with pytest.raises(AutenticacionError):  # y no puede volver a entrar
        iniciar_sesion(db, USUARIO_EMPLEADO_TEST, PASSWORD_TEST)

    # Caducidad por inactividad (30 min)
    t = {"v": 1000.0}
    monkeypatch.setattr(autorizacion, "_reloj", lambda: t["v"])
    adm = iniciar_sesion(db, USUARIO_ADMIN_TEST, PASSWORD_TEST)
    t["v"] += 29 * 60
    assert actor_desde_token(db, adm.token) is not None  # renueva la actividad
    t["v"] += 31 * 60
    with pytest.raises(PermisoDenegado):
        exigir_permiso(db, adm, Permiso.CASO_REGISTRAR)
    assert admin.token != adm.token


def test_exigir_permiso_no_confia_en_actor_rol(tmp_path: Path):
    db = _db(tmp_path)
    crear_usuarios_y_actor(db, "admin")
    emp = crear_usuarios_y_actor(db, "empleado")
    falso = Actor(token=emp.token, usuario_id=emp.usuario_id, usuario=emp.usuario, rol="admin")
    with pytest.raises(PermisoDenegado):
        exigir_permiso(db, falso, Permiso.HISTORIAL_ELIMINAR)
    otro_id = Actor(token=emp.token, usuario_id=1, usuario="admin_test", rol="admin")
    with pytest.raises(PermisoDenegado):
        exigir_permiso(db, otro_id, Permiso.HISTORIAL_ELIMINAR)
    with pytest.raises(PermisoDenegado):
        exigir_permiso(db, None, Permiso.CASO_REGISTRAR)
    assert _auditoria(db, "historial.eliminar", "denegado")


def test_cambio_de_password_forzado_se_aplica_en_la_logica(tmp_path: Path):
    db = _db(tmp_path)
    admin = crear_usuarios_y_actor(db, "admin")
    repo = UsuarioRepository(db)
    repo.crear(actor=admin, usuario="nuevo", password="temporal-1234", rol="empleado")
    nuevo = iniciar_sesion(db, "nuevo", "temporal-1234")
    with pytest.raises(PermisoDenegado):
        exigir_permiso(db, nuevo, Permiso.CASO_REGISTRAR)
    with pytest.raises(AutenticacionError):  # contraseña actual incorrecta
        repo.cambiar_propia_password(actor=nuevo, actual="equivocada-12", nueva="definitiva-1234")
    repo.cambiar_propia_password(actor=nuevo, actual="temporal-1234", nueva="definitiva-1234")
    assert exigir_permiso(db, nuevo, Permiso.CASO_REGISTRAR).rol == "empleado"
    with pytest.raises(PermisoDenegado):  # un empleado no administra usuarios
        repo.crear(actor=nuevo, usuario="otro", password="temporal-1234")


# ---------------------------------------------------------------------------
# Métodos destructivos: empleado denegado
# ---------------------------------------------------------------------------

def test_empleado_denegado_en_todos_los_metodos_destructivos(tmp_path: Path):
    motor = MotorAprendizajeHibrido(db_path=tmp_path / "m.db", models_dir=tmp_path / "models")
    db = motor.db
    admin = crear_usuarios_y_actor(db, "admin")
    emp = crear_usuarios_y_actor(db, "empleado")
    hid = _guardar_historial(db, admin)
    asiento = crear_asiento_manual(
        numero_operacion=1, glosa="Suscripción",
        lineas=[
            LineaAsiento(cuenta_codigo="65", debe="500", explicacion_monto="Gasto"),
            LineaAsiento(cuenta_codigo="10", haber="500", explicacion_monto="Efectivo"),
        ],
    )
    motor.aprender_de_confirmacion(
        "Se paga suscripción técnica por S/ 500", TipoOperacion.GASTO_SERVICIOS, asiento,
        fue_editado=True, actor=emp,  # ml.aprender SÍ lo puede el empleado
    )
    assert len(motor.listar_versiones()) == 2

    repo_h = HistorialRepository(db)
    repo_a = AprendizajeRepository(db)
    kw = dict(titulo="x", empresa="", periodo="", fecha_caso="", total_operaciones=0,
              activo_final=0, resultado_ejercicio=0, sesion_json="{}")
    llamadas = {
        "eliminar_ejercicio": lambda: repo_h.eliminar_ejercicio(hid, actor=emp),
        "guardar(registro_id) fila ajena": lambda: repo_h.guardar_ejercicio(registro_id=hid, actor=emp, **kw),
        "guardar(registro_id) sin actor": lambda: repo_h.guardar_ejercicio(registro_id=hid, **kw),
        "activar_version": lambda: repo_a.activar_version("v000", actor=emp),
        "desactivar_ejemplos": lambda: repo_a.desactivar_ejemplos(actor=emp),
        "restaurar_version": lambda: motor.restaurar_version("v000", actor=emp),
        "restaurar_version_anterior": lambda: motor.restaurar_version_anterior(actor=emp),
        "borrar_aprendizaje": lambda: motor.borrar_aprendizaje(actor=emp),
        "gestor.restaurar_version": lambda: motor.gestor.restaurar_version("v000", actor=emp),
        "gestor.borrar_aprendizaje": lambda: motor.gestor.borrar_aprendizaje(actor=emp),
        "aprender sin actor": lambda: motor.aprender_de_confirmacion(
            "texto", TipoOperacion.GASTO_SERVICIOS, asiento, fue_editado=False, actor=None),
    }
    for nombre, fn in llamadas.items():
        with pytest.raises(PermisoDenegado):
            fn()

    # Nada cambió
    assert len(_filas_historial(db)) == 1 and _filas_historial(db)[0]["titulo"] == "Caso base"
    assert motor.obtener_version_activa().version_tag == "v001"
    assert len(motor.listar_ejemplos()) == 1
    assert len(_auditoria(db, "ml.restaurar_version", "denegado")) >= 3

    # El administrador sí puede
    assert motor.restaurar_version_anterior(actor=admin).version_tag == "v000"
    assert motor.restaurar_version("v001", actor=admin).version_tag == "v001"
    assert motor.borrar_aprendizaje(actor=admin).version_tag == "v000"
    assert motor.listar_ejemplos() == []
    assert repo_h.eliminar_ejercicio(hid, actor=admin) is True
    assert _auditoria(db, "historial.eliminar", "ok") and _auditoria(db, "ml.reset", "ok")
    assert _auditoria(db, "ml.aprender", "ok")


def test_empleado_solo_sobrescribe_filas_de_su_sesion(tmp_path: Path):
    db = _db(tmp_path)
    admin = crear_usuarios_y_actor(db, "admin")
    emp = crear_usuarios_y_actor(db, "empleado")
    original = _guardar_historial(db, admin, "Original")
    repo = HistorialRepository(db)
    propio = _guardar_historial(db, emp, "Mio")
    kw = dict(empresa="", periodo="", fecha_caso="", total_operaciones=0, activo_final=0,
              resultado_ejercicio=0, sesion_json="{}")
    assert repo.guardar_ejercicio(titulo="Mio v2", registro_id=propio, actor=emp, **kw) == propio
    with pytest.raises(PermisoDenegado):
        repo.guardar_ejercicio(titulo="Hack", registro_id=original, actor=emp, **kw)
    assert [f["titulo"] for f in _filas_historial(db)] == ["Original", "Mio v2"]
    # Tras un nuevo login ya no es "su sesión": no puede tocar ni su propia fila anterior
    nueva = iniciar_sesion(db, USUARIO_EMPLEADO_TEST, PASSWORD_TEST)
    with pytest.raises(PermisoDenegado):
        repo.guardar_ejercicio(titulo="x", registro_id=propio, actor=nueva, **kw)
    # El admin sobrescribe cualquiera
    assert repo.guardar_ejercicio(titulo="Admin edita", registro_id=original, actor=admin, **kw) == original


# ---------------------------------------------------------------------------
# Usuarios: último admin, inmutabilidad
# ---------------------------------------------------------------------------

def test_ultimo_admin_protegido_por_trigger_y_repositorio(tmp_path: Path):
    db = _db(tmp_path)
    admin = crear_usuarios_y_actor(db, "admin")
    repo = UsuarioRepository(db)
    with pytest.raises(ContabilidadError, match="al menos un administrador"):
        repo.desactivar(actor=admin, usuario_id=admin.usuario_id)
    with pytest.raises(ContabilidadError, match="al menos un administrador"):
        repo.cambiar_rol(actor=admin, usuario_id=admin.usuario_id, rol="empleado")
    # Trigger directo (cliente SQLite cualquiera)
    with pytest.raises(sqlite3.IntegrityError):
        with db.conexion() as conn:
            conn.execute("UPDATE usuarios SET activo = 0")
    with pytest.raises(sqlite3.IntegrityError):
        with db.conexion() as conn:
            conn.execute("DELETE FROM usuarios")
    # Con un segundo admin sí se puede degradar al primero
    otro = repo.crear(actor=admin, usuario="admin2", password="clave-admin-2-ok", rol="admin")
    repo.cambiar_rol(actor=admin, usuario_id=admin.usuario_id, rol="empleado")
    # ... pero el nuevo ya es el último
    with pytest.raises(sqlite3.IntegrityError):
        with db.conexion() as conn:
            conn.execute("UPDATE usuarios SET activo = 0 WHERE id = ?", (otro,))


def test_gestion_de_usuarios_reset_y_revocacion(tmp_path: Path):
    db = _db(tmp_path)
    admin = crear_usuarios_y_actor(db, "admin")
    emp = crear_usuarios_y_actor(db, "empleado")
    repo = UsuarioRepository(db)
    repo.restablecer_password(actor=admin, usuario_id=emp.usuario_id, password_temporal="temporal-nueva-1")
    assert actor_desde_token(db, emp.token) is None  # sesiones revocadas
    nuevo = iniciar_sesion(db, USUARIO_EMPLEADO_TEST, "temporal-nueva-1")
    with pytest.raises(PermisoDenegado):  # debe cambiarla primero
        exigir_permiso(db, nuevo, Permiso.CASO_REGISTRAR)
    repo.desactivar(actor=admin, usuario_id=emp.usuario_id)
    assert actor_desde_token(db, nuevo.token) is None
    with pytest.raises(ContabilidadError):
        repo.crear(actor=admin, usuario=USUARIO_EMPLEADO_TEST.upper(), password="otra-clave-larga")
    assert [u.usuario for u in repo.listar(actor=admin)] == [USUARIO_ADMIN_TEST, USUARIO_EMPLEADO_TEST]
    # los hashes no salen del repositorio
    assert "password_hash" not in repo.listar(actor=admin)[0].model_dump()


def test_auditoria_es_de_solo_insercion_y_solo_admin_la_lee(tmp_path: Path):
    db = _db(tmp_path)
    admin = crear_usuarios_y_actor(db, "admin")
    emp = crear_usuarios_y_actor(db, "empleado")
    aud = AuditoriaRepository(db)
    assert aud.listar(actor=admin)
    with pytest.raises(PermisoDenegado):
        aud.listar(actor=emp)
    with pytest.raises(sqlite3.IntegrityError):
        with db.conexion() as conn:
            conn.execute("UPDATE auditoria SET detalle = 'x'")
    with pytest.raises(sqlite3.IntegrityError):
        with db.conexion() as conn:
            conn.execute("DELETE FROM auditoria")
    # Ninguna fila contiene contraseñas ni hashes
    with db.conexion() as conn:
        texto = " ".join(str(tuple(r)) for r in conn.execute("SELECT * FROM auditoria"))
    assert PASSWORD_TEST not in texto and "pbkdf2" not in texto


# ---------------------------------------------------------------------------
# Migración
# ---------------------------------------------------------------------------

_DDL_ANTIGUO = """
CREATE TABLE aprendizaje_ejemplos (
    id INTEGER PRIMARY KEY AUTOINCREMENT, texto_original TEXT NOT NULL, texto_normalizado TEXT NOT NULL,
    tokens_clave TEXT NOT NULL, tipo_operacion TEXT NOT NULL, plantilla_json TEXT NOT NULL,
    fue_corregido INTEGER NOT NULL DEFAULT 1, peso REAL NOT NULL DEFAULT 1.0, activo INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now')));
CREATE TABLE versiones_modelo (
    id INTEGER PRIMARY KEY AUTOINCREMENT, version_tag TEXT NOT NULL UNIQUE, ruta_artefacto TEXT NOT NULL,
    num_ejemplos_total INTEGER NOT NULL DEFAULT 0, num_correcciones INTEGER NOT NULL DEFAULT 0,
    accuracy_antes REAL NOT NULL DEFAULT 0.0, accuracy_despues REAL NOT NULL DEFAULT 0.0,
    es_activa INTEGER NOT NULL DEFAULT 0, notas TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now')));
CREATE TABLE historial_ejercicios (
    id INTEGER PRIMARY KEY AUTOINCREMENT, titulo TEXT NOT NULL, empresa TEXT NOT NULL DEFAULT '',
    periodo TEXT NOT NULL DEFAULT '', fecha_caso TEXT NOT NULL DEFAULT '',
    total_operaciones INTEGER NOT NULL DEFAULT 0, activo_final REAL NOT NULL DEFAULT 0.0,
    resultado_ejercicio REAL NOT NULL DEFAULT 0.0, sesion_json TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')));
INSERT INTO aprendizaje_ejemplos (texto_original, texto_normalizado, tokens_clave, tipo_operacion, plantilla_json)
    VALUES ('a', 'a', '["a"]', 'OTRO', '{}'), ('b', 'b', '["b"]', 'OTRO', '{}');
INSERT INTO versiones_modelo (version_tag, ruta_artefacto, es_activa) VALUES ('v000', 'x.joblib', 1);
INSERT INTO historial_ejercicios (titulo, sesion_json) VALUES ('Uno', '{"a":1}'), ('Dos', '{"b":2}'), ('Tres', '{}');
"""
_TABLAS_ANTIGUAS = ("aprendizaje_ejemplos", "versiones_modelo", "historial_ejercicios")


def test_migracion_conserva_filas_de_una_bd_antigua_y_crea_backup(tmp_path: Path):
    ruta = tmp_path / "vieja.db"
    conn = sqlite3.connect(ruta)
    conn.executescript(_DDL_ANTIGUO)
    conn.commit()
    antes = {t: [tuple(r) for r in conn.execute(f"SELECT * FROM {t} ORDER BY id")] for t in _TABLAS_ANTIGUAS}
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 0
    conn.close()

    DatabaseManager(ruta)
    DatabaseManager(ruta)  # idempotente: no vuelve a respaldar

    conn = sqlite3.connect(ruta)
    despues = {t: [tuple(r) for r in conn.execute(f"SELECT * FROM {t} ORDER BY id")] for t in _TABLAS_ANTIGUAS}
    assert despues == antes
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 2
    tablas = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"usuarios", "auditoria"} <= tablas
    triggers = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='trigger'")}
    assert {"trg_usuarios_no_delete", "trg_usuarios_ultimo_admin", "trg_aud_no_update", "trg_aud_no_delete"} <= triggers
    conn.close()

    backups = list(tmp_path.glob("vieja.db.bak-v0-*"))
    assert len(backups) == 1
    cb = sqlite3.connect(backups[0])
    assert cb.execute("SELECT COUNT(*) FROM historial_ejercicios").fetchone()[0] == 3
    assert cb.execute("SELECT COUNT(*) FROM aprendizaje_ejemplos").fetchone()[0] == 2
    cb.close()


def test_bd_nueva_vacia_no_genera_backup_y_queda_en_version_2(tmp_path: Path):
    db = DatabaseManager(tmp_path / "nueva.db")
    DatabaseManager(tmp_path / "nueva.db")
    assert list(tmp_path.glob("nueva.db.bak-*")) == []
    with db.conexion() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 2
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1


# ---------------------------------------------------------------------------
# UI (AppTest)
# ---------------------------------------------------------------------------

def _app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, nombre: str) -> AppTest:
    monkeypatch.setenv("CONTABILIDAD_DB_PATH", str(tmp_path / f"{nombre}.db"))
    monkeypatch.setenv("CONTABILIDAD_MODELS_DIR", str(tmp_path / f"models_{nombre}"))
    return AppTest.from_file(RUTA_APP, default_timeout=20)


def _claves_botones(at: AppTest) -> set[str]:
    return {b.key for b in at.button if b.key}


def _hay_menu(at: AppTest) -> bool:
    return "nav_radio" in {r.key for r in at.radio}


def test_apptest_sin_usuarios_muestra_admin_inicial_y_luego_login(tmp_path, monkeypatch):
    at = _app(tmp_path, monkeypatch, "gate")
    at.run()
    assert not at.exception
    assert "btn_crear_admin" in _claves_botones(at)
    assert not _hay_menu(at)  # no se construye el menú

    at.text_input(key="admin_usuario").set_value("jefe")
    at.text_input(key="admin_password").set_value("clave-muy-larga-1")
    at.text_input(key="admin_password2").set_value("distinta-larga-1")
    at.button(key="btn_crear_admin").click().run()
    assert any("no coinciden" in e.value for e in at.error)
    assert UsuarioRepository(DatabaseManager()).contar() == 0

    # El formulario usa clear_on_submit=True (la contraseña no queda en el estado): se reescribe todo
    at.text_input(key="admin_usuario").set_value("jefe")
    at.text_input(key="admin_password").set_value("clave-muy-larga-1")
    at.text_input(key="admin_password2").set_value("clave-muy-larga-1")
    at.button(key="btn_crear_admin").click().run()
    assert not at.exception
    assert UsuarioRepository(DatabaseManager()).contar() == 1
    assert "auth_token" in at.session_state
    assert _hay_menu(at)
    # La pantalla de admin inicial ya no vuelve a aparecer
    assert "btn_crear_admin" not in _claves_botones(at)


def test_apptest_login_con_clave_incorrecta_y_correcta_y_logout(tmp_path, monkeypatch):
    at = _app(tmp_path, monkeypatch, "login")
    db = DatabaseManager(tmp_path / "login.db")
    crear_usuarios_y_actor(db, "empleado")
    at.run()
    assert "btn_login" in _claves_botones(at) and not _hay_menu(at)
    at.text_input(key="login_usuario").set_value(USUARIO_EMPLEADO_TEST)
    at.text_input(key="login_password").set_value("mala-clave-000")
    at.button(key="btn_login").click().run()
    assert any(e.value == "Usuario o contraseña incorrectos." for e in at.error)
    assert "auth_token" not in at.session_state

    at.text_input(key="login_usuario").set_value(USUARIO_EMPLEADO_TEST)
    at.text_input(key="login_password").set_value(PASSWORD_TEST)
    at.button(key="btn_login").click().run()
    assert not at.exception
    token = at.session_state["auth_token"]
    assert "btn_cerrar_sesion" in _claves_botones(at)

    at.button(key="btn_cerrar_sesion").click().run()
    assert not at.exception
    assert "auth_token" not in at.session_state
    assert actor_desde_token(db, token) is None
    assert "btn_login" in _claves_botones(at)


def test_apptest_empleado_no_ve_botones_restringidos_y_admin_si(tmp_path, monkeypatch):
    at_admin = _app(tmp_path, monkeypatch, "botones")
    admin = login_apptest(at_admin, tmp_path, "admin")
    _guardar_historial(DatabaseManager(tmp_path / "botones.db"), admin)

    at_admin.run()
    at_admin.radio(key="nav_radio").set_value("aprendizaje").run()
    assert not at_admin.exception
    assert {"btn_rollback_ml", "btn_reset_ml"} <= _claves_botones(at_admin)
    at_admin.radio(key="nav_radio").set_value("historial").run()
    assert "btn_hist_eliminar" in _claves_botones(at_admin)
    assert any("Usuarios" in o for o in at_admin.radio(key="nav_radio").options)

    at_emp = _app(tmp_path, monkeypatch, "botones")
    login_apptest(at_emp, tmp_path, "empleado")
    at_emp.run()
    at_emp.radio(key="nav_radio").set_value("aprendizaje").run()
    assert not at_emp.exception
    assert not {"btn_rollback_ml", "btn_reset_ml"} & _claves_botones(at_emp)
    assert any("solo administrador" in c.value.lower() for c in at_emp.caption)
    at_emp.radio(key="nav_radio").set_value("historial").run()
    assert not at_emp.exception
    claves = _claves_botones(at_emp)
    assert "btn_hist_cargar" in claves and "btn_hist_eliminar" not in claves
    assert not any("Usuarios" in o for o in at_emp.radio(key="nav_radio").options)


def test_apptest_navegacion_forzada_a_usuarios_como_empleado_es_denegada(tmp_path, monkeypatch):
    at = _app(tmp_path, monkeypatch, "forzada")
    login_apptest(at, tmp_path, "empleado")
    at.run()
    # Navegación forzada (el menú del empleado no contiene 'usuarios'; la app reinicia y deniega)
    at.session_state["navegar_a"] = "usuarios"
    at.run()
    assert not at.exception
    assert any("Acceso denegado" in e.value for e in at.error)
    assert "btn_usr_crear" not in _claves_botones(at)


def test_apptest_admin_ve_y_usa_la_pantalla_de_usuarios(tmp_path, monkeypatch):
    at = _app(tmp_path, monkeypatch, "usuarios")
    login_apptest(at, tmp_path, "admin")
    at.run()
    at.radio(key="nav_radio").set_value("usuarios").run()
    assert not at.exception
    assert [h for h in at.header if h.value == "Usuarios"]
    at.text_input(key="usr_nuevo_usuario").set_value("maria")
    at.text_input(key="usr_nuevo_pw").set_value("temporal-1234")
    at.button(key="btn_usr_crear").click().run()
    assert not at.exception
    db = DatabaseManager(tmp_path / "usuarios.db")
    repo = UsuarioRepository(db)
    admin = iniciar_sesion(db, USUARIO_ADMIN_TEST, PASSWORD_TEST)
    creado = [u for u in repo.listar(actor=admin) if u.usuario == "maria"]
    assert creado and creado[0].debe_cambiar_password and creado[0].rol == "empleado"


def test_apptest_usuario_con_cambio_forzado_ve_la_pantalla_de_cambio(tmp_path, monkeypatch):
    at = _app(tmp_path, monkeypatch, "forzado")
    db = DatabaseManager(tmp_path / "forzado.db")
    admin = crear_usuarios_y_actor(db, "admin")
    UsuarioRepository(db).crear(actor=admin, usuario="nuevo", password="temporal-1234")
    at.session_state["auth_token"] = iniciar_sesion(db, "nuevo", "temporal-1234").token
    at.run()
    assert "btn_cf_guardar" in _claves_botones(at)
    assert not _hay_menu(at)
    at.text_input(key="cf_actual").set_value("temporal-1234")
    at.text_input(key="cf_nueva").set_value("definitiva-1234")
    at.text_input(key="cf_confirma").set_value("definitiva-1234")
    at.button(key="btn_cf_guardar").click().run()
    assert not at.exception
    assert _hay_menu(at)


def _generar_caso_como(at: AppTest) -> None:
    """Flujo completo: balance inicial -> 1 operación -> confirmar -> generar reportes (guarda en historial)."""
    at.run()
    for cod in ("10", "50"):
        at.text_input(key="bi_cod_nuevo").set_value(cod).run()
        at.number_input(key="bi_monto_nuevo").set_value(50000.0).run()
        at.button(key="btn_agregar_cuenta_bi").click().run()
    at.button(key="btn_finalizar_bi").click().run()
    at.text_input(key="txt_nueva_op_1a1").set_value("Se pagan planillas por S/ 4,000 en efectivo.").run()
    at.button(key="btn_agregar_op_1a1").click().run()
    at.button(key="btn_confirmar_0").click().run()
    at.button(key="btn_generar_reportes_finales").click().run()
    assert not at.exception


def test_apptest_empleado_recalcula_caso_cargado_inserta_fila_nueva(tmp_path, monkeypatch):
    # 1) El administrador crea el ejercicio original
    at_admin = _app(tmp_path, monkeypatch, "rev")
    login_apptest(at_admin, tmp_path, "admin")
    _generar_caso_como(at_admin)
    db = DatabaseManager(tmp_path / "rev.db")
    filas = _filas_historial(db)
    assert len(filas) == 1
    original = tuple(filas[0])

    # 2) El empleado lo carga y recalcula
    at = _app(tmp_path, monkeypatch, "rev")
    login_apptest(at, tmp_path, "empleado")
    at.run()
    at.radio(key="nav_radio").set_value("historial").run()
    assert any("no se modifica" in c.value for c in at.caption)
    at.button(key="btn_hist_cargar").click().run()
    assert not at.exception
    sesion = at.session_state["sesion_caso"]
    assert sesion.historial_id is None and sesion.historial_origen_id == original[0]

    at.radio(key="nav_radio").set_value("estados").run()
    assert not at.exception
    filas = _filas_historial(db)
    assert len(filas) == 2
    assert tuple(filas[0]) == original  # el original NO cambió
    assert filas[1]["titulo"].endswith(f"(rev. de #{original[0]})")
    assert at.session_state["sesion_caso"].historial_id == filas[1]["id"]

    # 3) Un nuevo recálculo (otro COK) actualiza SU fila, no crea otra ni toca el original
    at.text_input(key="input_cok_estados_unificado").set_value("15").run()
    assert not at.exception
    filas = _filas_historial(db)
    assert len(filas) == 2 and tuple(filas[0]) == original
    assert filas[1]["titulo"].endswith(f"(rev. de #{original[0]})")
    assert not at.warning


def test_apptest_admin_recalcula_y_sobrescribe_el_original(tmp_path, monkeypatch):
    at = _app(tmp_path, monkeypatch, "adm_over")
    login_apptest(at, tmp_path, "admin")
    _generar_caso_como(at)
    db = DatabaseManager(tmp_path / "adm_over.db")
    at.radio(key="nav_radio").set_value("historial").run()
    at.button(key="btn_hist_cargar").click().run()
    assert at.session_state["sesion_caso"].historial_id == 1
    at.radio(key="nav_radio").set_value("estados").run()
    at.text_input(key="input_cok_estados_unificado").set_value("12").run()
    assert not at.exception
    assert len(_filas_historial(db)) == 1


def test_apptest_permiso_denegado_al_guardar_muestra_aviso_y_no_se_silencia(tmp_path, monkeypatch):
    at = _app(tmp_path, monkeypatch, "aviso")
    login_apptest(at, tmp_path, "empleado")
    _generar_caso_como(at)
    db = DatabaseManager(tmp_path / "aviso.db")
    assert len(_filas_historial(db)) == 1
    # Sesión con un historial_id ajeno (no creado en esta sesión de login) -> denegado con aviso visible
    admin = iniciar_sesion(db, USUARIO_ADMIN_TEST, PASSWORD_TEST)
    ajena = _guardar_historial(db, admin, "Ajena")
    at.session_state["sesion_caso"].historial_id = ajena
    at.text_input(key="input_cok_estados_unificado").set_value("20").run()
    assert not at.exception
    assert any("No se guardó en el historial" in w.value for w in at.warning)
    assert [f["titulo"] for f in _filas_historial(db)][1] == "Ajena"
    assert _auditoria(db, "historial.sobrescribir", "denegado")


# ---------------------------------------------------------------------------
# CLI reset-password
# ---------------------------------------------------------------------------

def test_cli_reset_password_restablece_desbloquea_y_audita(tmp_path: Path):
    from contabilidad.cli import main as cli_main
    from contabilidad.cli import restablecer_password_consola

    db = DatabaseManager()  # BD temporal aislada por conftest
    crear_usuarios_y_actor(db, "admin")
    for _ in range(5):
        with pytest.raises(AutenticacionError):
            iniciar_sesion(db, USUARIO_ADMIN_TEST, "mala-clave-000")
    pw = iter(["nueva-clave-segura-1", "nueva-clave-segura-1"])
    assert restablecer_password_consola(USUARIO_ADMIN_TEST, pedir_password=lambda _m: next(pw)) == 0
    assert iniciar_sesion(db, USUARIO_ADMIN_TEST, "nueva-clave-segura-1").rol == "admin"
    assert _auditoria(db, "cli.reset_password", "ok")
    assert "nueva-clave-segura-1" not in str([tuple(r) for r in _auditoria(db, "cli.reset_password")])

    # Contraseñas distintas o política incumplida: error y sin cambios
    pw = iter(["nueva-clave-segura-2", "otra-distinta-larga"])
    assert restablecer_password_consola(USUARIO_ADMIN_TEST, pedir_password=lambda _m: next(pw)) == 1
    pw = iter(["corta", "corta"])
    assert restablecer_password_consola(USUARIO_ADMIN_TEST, pedir_password=lambda _m: next(pw)) == 1
    assert iniciar_sesion(db, USUARIO_ADMIN_TEST, "nueva-clave-segura-1")
    assert callable(cli_main)


def test_cli_reset_password_ofrece_crear_admin_si_no_existe():
    from contabilidad.cli import restablecer_password_consola

    db = DatabaseManager()
    pw = iter(["clave-admin-nuevo-1", "clave-admin-nuevo-1"])
    assert restablecer_password_consola("recien", pedir_password=lambda _m: next(pw), preguntar=lambda _m: "n") == 1
    assert UsuarioRepository(db).contar() == 0
    assert restablecer_password_consola("recien", pedir_password=lambda _m: next(pw), preguntar=lambda _m: "s") == 0
    assert iniciar_sesion(db, "recien", "clave-admin-nuevo-1").rol == "admin"
