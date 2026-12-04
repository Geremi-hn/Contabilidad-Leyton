"""Pruebas de las correcciones de la revisión de seguridad (S-1, M-2, S-5, S-3/S-4, S-2, N-1)."""

from __future__ import annotations

import subprocess
import sys
import textwrap
import threading
import time
from decimal import Decimal
from pathlib import Path

import pytest

from conftest import (
    PASSWORD_TEST,
    USUARIO_ADMIN_TEST,
    USUARIO_EMPLEADO_TEST,
    crear_usuarios_y_actor,
    login_apptest,
)
from contabilidad.db import autorizacion
from contabilidad.db.autorizacion import iniciar_sesion
from contabilidad.db.database import DatabaseManager
from contabilidad.db.repositories import (
    AprendizajeRepository,
    AuditoriaRepository,
    HistorialRepository,
)
from contabilidad.domain.exceptions import AutenticacionError, PermisoDenegado
from contabilidad.domain.moneda import parsear_tasa_texto, validar_tasa
from contabilidad.ml import MotorAprendizajeHibrido
from contabilidad.ml.classifier import ModeloOperacionesML
from test_roles_login import _app, _generar_caso_como

SRC = Path(__file__).resolve().parents[1] / "src"
KW_EJ = dict(
    titulo="T", empresa="E", periodo="2026", fecha_caso="31/12/2026",
    total_operaciones=1, activo_final=1.0, resultado_ejercicio=1.0, sesion_json="{}",
)


# ---------------------------------------------------------------------------
# S-1: sin fuga de estado entre usuarios de la misma pestaña
# ---------------------------------------------------------------------------

def _login_ui(at, usuario: str) -> None:
    at.text_input(key="login_usuario").set_value(usuario)
    at.text_input(key="login_password").set_value(PASSWORD_TEST)
    at.button(key="btn_login").click().run()


def test_s1_token_caducado_y_login_de_otro_usuario_no_hereda_el_caso(tmp_path, monkeypatch):
    at = _app(tmp_path, monkeypatch, "fuga")
    login_apptest(at, tmp_path, "admin")
    _generar_caso_como(at)
    assert at.session_state["sesion_caso"].historial_id == 1

    # Caduca el token del administrador (se pierde la sesión del servidor)
    autorizacion._SESIONES.clear()
    at.run()
    assert not at.exception
    assert "sesion_caso" not in at.session_state and "auth_token" not in at.session_state

    # Entra un empleado en la misma pestaña
    crear_usuarios_y_actor(DatabaseManager(tmp_path / "fuga.db"), "empleado")
    _login_ui(at, USUARIO_EMPLEADO_TEST)
    assert not at.exception
    assert "auth_token" in at.session_state
    assert "sesion_caso" not in at.session_state
    assert "historial_id" not in at.session_state
    assert "_cache_reportes_pcge" not in at.session_state


def test_s1_login_limpia_restos_aunque_no_hubiera_logout(tmp_path, monkeypatch):
    at = _app(tmp_path, monkeypatch, "resto")
    crear_usuarios_y_actor(DatabaseManager(tmp_path / "resto.db"), "empleado")
    at.run()
    at.session_state["sesion_caso"] = "dato-del-usuario-anterior"
    at.session_state["saldos_editor_data"] = {"x": 1}
    at.session_state["moneda_equivalente"] = "USD"
    _login_ui(at, USUARIO_EMPLEADO_TEST)
    assert not at.exception
    assert "sesion_caso" not in at.session_state  # (la app recrea saldos_editor_data vacío)
    assert at.session_state["saldos_editor_data"] != {"x": 1}
    assert "moneda_equivalente" not in at.session_state or at.session_state["moneda_equivalente"] != "USD"
    assert at.session_state["auth_token"]


def test_s1_logout_borra_el_estado(tmp_path, monkeypatch):
    at = _app(tmp_path, monkeypatch, "logout")
    login_apptest(at, tmp_path, "admin")
    at.run()
    at.session_state["sesion_caso"] = "x"
    at.button(key="btn_cerrar_sesion").click().run()
    assert "sesion_caso" not in at.session_state and "auth_token" not in at.session_state


# ---------------------------------------------------------------------------
# M-2: tag y artefacto atómicos
# ---------------------------------------------------------------------------

def _motor(tmp_path: Path) -> MotorAprendizajeHibrido:
    return MotorAprendizajeHibrido(db_path=tmp_path / "m.db", models_dir=tmp_path / "models")


def test_m2_un_solo_proceso_mantiene_tags_y_archivos(tmp_path):
    motor = _motor(tmp_path)
    admin = crear_usuarios_y_actor(motor.db, "admin")
    assert [v.version_tag for v in motor.listar_versiones()] == ["v000"]
    v1 = motor.gestor.reentrenar_incremental(actor=admin)
    v2 = motor.gestor.reentrenar_incremental(actor=admin)
    assert (v1.version_tag, v2.version_tag) == ("v001", "v002")
    assert sorted(p.name for p in (tmp_path / "models").iterdir()) == [
        "modelo_v000.joblib", "modelo_v001.joblib", "modelo_v002.joblib",
    ]
    assert Path(v2.ruta_artefacto).name == "modelo_v002.joblib"


def test_m2_nunca_sobrescribe_un_artefacto_existente(tmp_path):
    motor = _motor(tmp_path)
    admin = crear_usuarios_y_actor(motor.db, "admin")
    huerfano = tmp_path / "models" / "modelo_v001.joblib"
    huerfano.write_bytes(b"ARTEFACTO-AJENO")
    v = motor.gestor.reentrenar_incremental(actor=admin)
    assert v.version_tag == "v002"
    assert huerfano.read_bytes() == b"ARTEFACTO-AJENO"


def test_m2_fallo_al_escribir_no_deja_fila_ni_temporales(tmp_path):
    motor = _motor(tmp_path)
    admin = crear_usuarios_y_actor(motor.db, "admin")

    def falla(_ruta):
        raise OSError("disco lleno")

    with pytest.raises(OSError):
        motor.repo.reservar_y_guardar_version(
            models_dir=tmp_path / "models", escribir_artefacto=falla, num_ejemplos_total=1,
            num_correcciones=0, accuracy_antes=0.0, accuracy_despues=0.0, actor=admin,
        )
    assert [v.version_tag for v in motor.listar_versiones()] == ["v000"]
    assert sorted(p.name for p in (tmp_path / "models").iterdir()) == ["modelo_v000.joblib"]


def test_m2_carrera_de_hilos_tags_unicos_y_artefactos_intactos(tmp_path, monkeypatch):
    m1, m2 = _motor(tmp_path), _motor(tmp_path)
    admin = crear_usuarios_y_actor(m1.db, "admin")
    original = ModeloOperacionesML.guardar

    def lento(self, ruta):
        time.sleep(0.4)  # fuerza el solapamiento de los dos reentrenamientos
        original(self, ruta)

    monkeypatch.setattr(ModeloOperacionesML, "guardar", lento)
    res: dict[int, object] = {}

    def run(i, m):
        try:
            res[i] = m.gestor.reentrenar_incremental(actor=admin, notas=f"hilo{i}")
        except Exception as err:  # pragma: no cover - se verifica abajo
            res[i] = err

    ts = [threading.Thread(target=run, args=(i, m)) for i, m in enumerate((m1, m2))]
    [t.start() for t in ts]
    [t.join() for t in ts]
    versiones = [res[0], res[1]]
    assert all(not isinstance(v, Exception) for v in versiones), versiones
    tags = sorted(v.version_tag for v in versiones)
    assert tags == ["v001", "v002"]
    rutas = {v.ruta_artefacto for v in versiones}
    assert len(rutas) == 2 and all(Path(r).is_file() for r in rutas)
    assert sorted(p.name for p in (tmp_path / "models").iterdir()) == [
        "modelo_v000.joblib", "modelo_v001.joblib", "modelo_v002.joblib",
    ]
    for v in versiones:  # cada artefacto es cargable
        ModeloOperacionesML.cargar(v.ruta_artefacto)


_SCRIPT_PROC = textwrap.dedent(
    """
    import sys, time
    sys.path.insert(0, sys.argv[1])
    from contabilidad.db.autorizacion import iniciar_sesion
    from contabilidad.ml import MotorAprendizajeHibrido
    db, models, usuario, pw, t0 = sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5], float(sys.argv[6])
    m = MotorAprendizajeHibrido(db_path=db, models_dir=models)
    actor = iniciar_sesion(m.db, usuario, pw)
    while time.time() < t0:
        time.sleep(0.005)
    print(m.gestor.reentrenar_incremental(actor=actor).version_tag)
    """
)


def test_m2_carrera_entre_procesos(tmp_path):
    motor = _motor(tmp_path)
    crear_usuarios_y_actor(motor.db, "admin")
    script = tmp_path / "proc.py"
    script.write_text(_SCRIPT_PROC, encoding="utf-8")
    t0 = time.time() + 6  # ambos procesos arrancan, inician sesión y disparan a la vez
    procs = [
        subprocess.Popen(
            [sys.executable, "-I", str(script), str(SRC), str(tmp_path / "m.db"), str(tmp_path / "models"),
             USUARIO_ADMIN_TEST, PASSWORD_TEST, str(t0)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        for _ in range(2)
    ]
    salidas = [p.communicate(timeout=120) for p in procs]
    assert all(p.returncode == 0 for p in procs), salidas
    tags = sorted(o[0].strip() for o in salidas)
    assert tags == ["v001", "v002"]
    nombres = sorted(p.name for p in (tmp_path / "models").iterdir())
    assert nombres == ["modelo_v000.joblib", "modelo_v001.joblib", "modelo_v002.joblib"]
    assert [v.version_tag for v in motor.listar_versiones()] == ["v002", "v001", "v000"]


# ---------------------------------------------------------------------------
# S-5: no se guarda lo tecleado para usuarios inexistentes
# ---------------------------------------------------------------------------

def test_s5_login_fallido_de_usuario_inexistente_no_guarda_lo_tecleado(tmp_path):
    db = DatabaseManager(tmp_path / "a.db")
    crear_usuarios_y_actor(db, "admin")
    secreto = "MiClaveSecreta-987"
    with pytest.raises(AutenticacionError):
        iniciar_sesion(db, secreto, "otra")
    with pytest.raises(AutenticacionError):
        iniciar_sesion(db, USUARIO_ADMIN_TEST, "incorrecta-000")
    with db.conexion() as conn:
        filas = conn.execute("SELECT * FROM auditoria WHERE accion = 'login_fallido'").fetchall()
        volcado = " ".join(str(tuple(r)) for r in conn.execute("SELECT * FROM auditoria").fetchall())
    assert secreto not in volcado
    desconocido = [f for f in filas if f["usuario_id"] is None]
    assert desconocido and all(f["usuario"] == "" and f["detalle"] == "usuario desconocido" for f in desconocido)
    reales = [f for f in filas if f["usuario_id"] is not None]
    assert reales and all(f["usuario"] == USUARIO_ADMIN_TEST for f in reales)


# ---------------------------------------------------------------------------
# S-3 / S-4: escritores sin actor
# ---------------------------------------------------------------------------

def test_s3_guardar_version_y_reentrenar_exigen_actor(tmp_path):
    motor = _motor(tmp_path)
    emp = crear_usuarios_y_actor(motor.db, "empleado")
    antes = len(motor.listar_versiones())
    with pytest.raises(PermisoDenegado):
        motor.gestor.reentrenar_incremental()
    with pytest.raises(PermisoDenegado):
        motor.repo.guardar_version(
            version_tag="v999", ruta_artefacto="x", num_ejemplos_total=0, num_correcciones=0,
            accuracy_antes=0.0, accuracy_despues=0.0,
        )
    with pytest.raises(PermisoDenegado):
        motor.repo.reservar_y_guardar_version(
            models_dir=tmp_path / "models", escribir_artefacto=lambda r: None, num_ejemplos_total=0,
            num_correcciones=0, accuracy_antes=0.0, accuracy_despues=0.0,
        )
    assert len(motor.listar_versiones()) == antes
    # con actor autorizado (ml.aprender) funciona y queda auditado
    v = motor.gestor.reentrenar_incremental(actor=emp)
    assert v.version_tag == "v001"
    with motor.db.conexion() as conn:
        assert conn.execute(
            "SELECT 1 FROM auditoria WHERE accion = 'ml.aprender' AND objeto = 'ml:v001'"
        ).fetchone()


def test_s3_activar_version_interno_exige_ml_reset(tmp_path):
    motor = _motor(tmp_path)
    admin = crear_usuarios_y_actor(motor.db, "admin")
    emp = crear_usuarios_y_actor(motor.db, "empleado")
    motor.gestor.reentrenar_incremental(actor=admin)
    with pytest.raises(TypeError):
        motor.repo._activar_version_interno("v000")  # type: ignore[call-arg]
    with pytest.raises(PermisoDenegado):
        motor.repo._activar_version_interno("v000", actor=emp)
    with pytest.raises(PermisoDenegado):
        motor.repo._activar_version_interno("v000", actor=None)  # type: ignore[arg-type]
    assert motor.repo.obtener_version_activa().version_tag == "v001"
    assert motor.borrar_aprendizaje(actor=admin).version_tag == "v000"


def test_s3_arranque_con_bd_vacia_y_sin_sesion_crea_v000(tmp_path):
    motor = _motor(tmp_path)  # nadie ha iniciado sesión
    assert [v.version_tag for v in motor.listar_versiones()] == ["v000"]
    assert motor.obtener_version_activa().version_tag == "v000"


def test_s4_insert_de_historial_exige_actor_y_se_audita(tmp_path):
    db = DatabaseManager(tmp_path / "h.db")
    emp = crear_usuarios_y_actor(db, "empleado")
    repo = HistorialRepository(db)
    with pytest.raises(PermisoDenegado):
        repo.guardar_ejercicio(**KW_EJ)
    assert repo.listar_ejercicios() == []
    nuevo = repo.guardar_ejercicio(actor=emp, **KW_EJ)
    with db.conexion() as conn:
        assert conn.execute(
            "SELECT 1 FROM auditoria WHERE accion = 'historial.crear' AND objeto = ?", (f"historial:{nuevo}",)
        ).fetchone()


def test_s4_auditoria_no_tiene_escritor_publico():
    assert not hasattr(AuditoriaRepository, "registrar")
    assert not hasattr(AprendizajeRepository, "guardar_version_sin_actor")


# ---------------------------------------------------------------------------
# S-2: tope del bloqueo
# ---------------------------------------------------------------------------

def test_s2_bloqueo_con_tope_de_15_minutos_y_usuario_sin_distinguir_mayusculas(tmp_path):
    assert autorizacion.BLOQUEO_MAX_MIN == 15
    assert [autorizacion._duracion_bloqueo(n).total_seconds() for n in (0, 1, 2, 3, 9)] == [
        300, 600, 900, 900, 900,
    ]
    db = DatabaseManager(tmp_path / "l.db")
    crear_usuarios_y_actor(db, "admin")
    for _ in range(5):
        with pytest.raises(AutenticacionError):
            iniciar_sesion(db, USUARIO_ADMIN_TEST.upper(), "mala-clave-111")
    with db.conexion() as conn:
        assert conn.execute("SELECT bloqueado_hasta FROM usuarios").fetchone()[0] is not None
    # Anónimos: «Fantasma» y «fantasma» comparten contador
    for n in range(5):
        with pytest.raises(AutenticacionError):
            iniciar_sesion(db, "Fantasma" if n % 2 else "fantasma", "x")
    assert "fantasma" in autorizacion._FALLOS_ANONIMOS and len(autorizacion._FALLOS_ANONIMOS) == 1


# ---------------------------------------------------------------------------
# N-1: validación de la tasa
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("texto", ["1e400", "1e5", "١٢", "99999999", "0", "-1", "+3.75", "3.1234567", "", " ", "1_0", "10000.01", "NaN"])
def test_n1_texto_de_tasa_rechazado(texto):
    with pytest.raises(ValueError):
        parsear_tasa_texto(texto)


@pytest.mark.parametrize("texto,esperado", [("3.75", "3.75"), (" 3.75 ", "3.75"), ("10000", "10000"), ("0.000001", "0.000001")])
def test_n1_texto_de_tasa_valido(texto, esperado):
    assert parsear_tasa_texto(texto) == Decimal(esperado)


def test_n1_validar_tasa_decimal_con_tope():
    for malo in (Decimal("1e400"), Decimal("1e5"), Decimal("99999999"), Decimal("10000.000001"), Decimal("0"), Decimal("-1"),
                 Decimal("NaN"), Decimal("Infinity"), 3.75, True):
        with pytest.raises(ValueError):
            validar_tasa(malo)  # type: ignore[arg-type]
    assert validar_tasa(Decimal("10000")) == Decimal("10000")
