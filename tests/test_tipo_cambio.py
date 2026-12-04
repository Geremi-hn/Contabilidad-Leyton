"""Pruebas del Cambio C: tipo de cambio (dominio, repositorio, migración v1->v2, UI y exportaciones)."""

from __future__ import annotations

import io
import json
import sqlite3
from decimal import Decimal
from pathlib import Path

import pytest
from openpyxl import load_workbook
from reportlab import rl_config
from streamlit.testing.v1 import AppTest

from conftest import crear_usuarios_y_actor, login_apptest
from contabilidad.db import autorizacion
from contabilidad.db.database import DatabaseManager
from contabilidad.db.repositories import AuditoriaRepository, TipoCambioRepository
from contabilidad.domain.exceptions import PermisoDenegado
from contabilidad.domain.moneda import (
    MONEDA_BASE,
    MONEDAS_EXTRANJERAS,
    TipoCambio,
    convertir_desde_pen,
    validar_moneda,
    validar_tasa,
)
from contabilidad.domain.permisos import Permiso, rol_tiene_permiso
from contabilidad.export import (
    HOJAS_EXCEL,
    exportar_excel_bytes,
    exportar_pdf_bytes,
    generar_workbook_excel,
)
from contabilidad.ui.background import huella_con_tipo_cambio
from test_fase7_excel import _caso_completo_export

RUTA_APP = Path(__file__).resolve().parents[1] / "app.py"
GOLDEN = Path(__file__).resolve().parent / "golden" / "excel_solo_pen.json"
_D = Decimal


# ---------------------------------------------------------------------------
# Dominio
# ---------------------------------------------------------------------------

def test_config_monedas():
    assert MONEDA_BASE == "PEN"
    assert MONEDAS_EXTRANJERAS == ("USD", "EUR", "GBP", "JPY", "CHF", "CNY")


def test_conversion_correcta_y_redondeo_half_up():
    assert convertir_desde_pen(_D("375.00"), _D("3.75")) == _D("100.00")
    assert convertir_desde_pen(_D("1.00"), _D("3")) == _D("0.33")
    assert convertir_desde_pen(_D("1.00"), _D("8")) == _D("0.13")  # 0.125 -> 0.13 (HALF_UP)
    assert convertir_desde_pen(_D("-1.00"), _D("8")) == _D("-0.13")
    assert convertir_desde_pen(_D("0.00"), _D("3.75")) == _D("0.00")
    assert convertir_desde_pen(_D("10"), _D("0.000001")) == _D("10000000.00")


@pytest.mark.parametrize("tasa", [_D("0"), _D("-1"), _D("-0.0001")])
def test_conversion_rechaza_tasa_no_positiva(tasa):
    with pytest.raises(ValueError):
        convertir_desde_pen(_D("10"), tasa)


def test_conversion_rechaza_float_y_no_finitos():
    with pytest.raises(ValueError):
        convertir_desde_pen(10.0, _D("3.75"))  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        convertir_desde_pen(_D("10"), 3.75)  # type: ignore[arg-type]
    for malo in (_D("NaN"), _D("Infinity")):
        with pytest.raises(ValueError):
            convertir_desde_pen(_D("10"), malo)


def test_validar_tasa():
    assert validar_tasa(_D("3.750000")) == _D("3.750000")
    for malo in (3.75, "3.75", 3, None, True, _D("0"), _D("-3"), _D("NaN"), _D("Infinity"),
                 _D("-Infinity"), _D("3.1234567")):
        with pytest.raises(ValueError):
            validar_tasa(malo)


def test_validar_moneda():
    assert validar_moneda(" usd ") == "USD"
    for malo in ("PEN", "XXX", "", "US", None, 840):
        with pytest.raises(ValueError):
            validar_moneda(malo)


def test_tipo_cambio_es_inmutable_y_permisos_en_matriz():
    tc = TipoCambio("USD", _D("3.75"), "2026-12-04 10:00:00", "admin")
    with pytest.raises(Exception):
        tc.tasa = _D("1")  # type: ignore[misc]
    assert rol_tiene_permiso("admin", Permiso.TC_CONSULTAR) and rol_tiene_permiso("empleado", Permiso.TC_CONSULTAR)
    assert rol_tiene_permiso("admin", Permiso.TC_MODIFICAR)
    assert not rol_tiene_permiso("empleado", Permiso.TC_MODIFICAR)


# ---------------------------------------------------------------------------
# Repositorio
# ---------------------------------------------------------------------------

def _db(tmp_path: Path) -> DatabaseManager:
    return DatabaseManager(tmp_path / "tc.db")


def test_vigente_es_la_ultima_por_moneda_y_el_historial_se_conserva(tmp_path: Path):
    db = _db(tmp_path)
    admin = crear_usuarios_y_actor(db, "admin")
    repo = TipoCambioRepository(db)
    assert repo.vigentes(actor=admin) == {} and repo.vigente("USD", actor=admin) is None
    repo.registrar(actor=admin, moneda="USD", tasa=_D("3.70"))
    repo.registrar(actor=admin, moneda="EUR", tasa=_D("4.10"), nota="BCRP")
    ultima = repo.registrar(actor=admin, moneda="usd", tasa=_D("3.7512"), nota="cierre")
    assert ultima.moneda == "USD" and ultima.tasa == _D("3.7512") and ultima.registrado_por == admin.usuario
    assert ultima.nota == "cierre" and ultima.id > 0
    assert repo.vigente("USD", actor=admin).tasa == _D("3.7512")
    vig = repo.vigentes(actor=admin)
    assert set(vig) == {"USD", "EUR"} and vig["EUR"].tasa == _D("4.10")
    hist = repo.historial("USD", actor=admin)
    assert [h.tasa for h in hist] == [_D("3.7512"), _D("3.70")]  # más reciente primero, nada se pierde
    assert len(repo.historial(None, actor=admin)) == 3


def test_tasa_se_guarda_como_texto_decimal(tmp_path: Path):
    db = _db(tmp_path)
    admin = crear_usuarios_y_actor(db, "admin")
    TipoCambioRepository(db).registrar(actor=admin, moneda="USD", tasa=_D("3.7500"))
    with db.conexion() as conn:
        fila = conn.execute("SELECT typeof(tasa) t, tasa FROM tipos_cambio").fetchone()
    assert fila["t"] == "text" and Decimal(fila["tasa"]) == _D("3.75")


def test_registrar_valida_tasa_y_moneda(tmp_path: Path):
    db = _db(tmp_path)
    admin = crear_usuarios_y_actor(db, "admin")
    repo = TipoCambioRepository(db)
    for moneda, tasa in (("USD", 3.75), ("USD", _D("0")), ("USD", _D("NaN")), ("USD", _D("1.1234567")),
                         ("PEN", _D("1")), ("XXX", _D("1"))):
        with pytest.raises(ValueError):
            repo.registrar(actor=admin, moneda=moneda, tasa=tasa)
    assert repo.historial(None, actor=admin) == []


def test_triggers_impiden_update_y_delete(tmp_path: Path):
    db = _db(tmp_path)
    admin = crear_usuarios_y_actor(db, "admin")
    TipoCambioRepository(db).registrar(actor=admin, moneda="USD", tasa=_D("3.75"))
    for sql in ("UPDATE tipos_cambio SET tasa = '9'", "DELETE FROM tipos_cambio"):
        with pytest.raises(sqlite3.DatabaseError, match="inmutable"):
            with db.conexion() as conn:
                conn.execute(sql)
    with db.conexion() as conn:
        assert conn.execute("SELECT tasa FROM tipos_cambio").fetchone()[0] == "3.75"


def test_empleado_no_registra_pero_si_consulta_y_se_audita(tmp_path: Path):
    db = _db(tmp_path)
    admin = crear_usuarios_y_actor(db, "admin")
    emp = crear_usuarios_y_actor(db, "empleado")
    repo = TipoCambioRepository(db)
    repo.registrar(actor=admin, moneda="USD", tasa=_D("3.75"))
    with pytest.raises(PermisoDenegado):
        repo.registrar(actor=emp, moneda="USD", tasa=_D("1.00"))
    assert repo.vigente("USD", actor=emp).tasa == _D("3.75")
    assert set(repo.vigentes(actor=emp)) == {"USD"} and len(repo.historial("USD", actor=emp)) == 1
    aud = AuditoriaRepository(db).listar(actor=admin)
    assert any(a.accion == "tc.modificar" and a.resultado == "denegado" and a.usuario == emp.usuario for a in aud)
    ok = [a for a in aud if a.accion == "tc.modificar" and a.resultado == "ok"]
    assert len(ok) == 1 and ok[0].objeto == "tc:USD" and ok[0].usuario == admin.usuario


def test_actor_falsificado_o_token_invalido_no_registra_ni_lee(tmp_path: Path):
    db = _db(tmp_path)
    admin = crear_usuarios_y_actor(db, "admin")
    emp = crear_usuarios_y_actor(db, "empleado")
    repo = TipoCambioRepository(db)
    falso_rol = autorizacion.Actor(token=emp.token, usuario_id=emp.usuario_id, usuario=emp.usuario, rol="admin")
    falso_token = autorizacion.Actor(token="x" * 40, usuario_id=admin.usuario_id, usuario=admin.usuario, rol="admin")
    for actor in (falso_rol, falso_token, None):
        with pytest.raises(PermisoDenegado):
            repo.registrar(actor=actor, moneda="USD", tasa=_D("3.75"))  # type: ignore[arg-type]
    with pytest.raises(PermisoDenegado):
        repo.vigentes(actor=falso_token)
    with pytest.raises(PermisoDenegado):
        repo.historial("USD", actor=None)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        repo.registrar(moneda="USD", tasa=_D("3.75"))  # type: ignore[call-arg]
    assert repo.historial(None, actor=admin) == []


# ---------------------------------------------------------------------------
# Migración v1 -> v2
# ---------------------------------------------------------------------------

def test_migracion_v1_a_v2_conserva_filas_sin_backup_extra(tmp_path: Path):
    ruta = tmp_path / "v1.db"
    db = DatabaseManager(ruta)  # crea esquema completo
    admin = crear_usuarios_y_actor(db, "admin")
    with db.conexion() as conn:
        conn.execute("INSERT INTO historial_ejercicios (titulo, sesion_json) VALUES ('Uno', '{\"a\":1}')")
        conn.execute("INSERT INTO versiones_modelo (version_tag, ruta_artefacto, es_activa) VALUES ('v000','x',1)")
    # Simula una BD v1: sin tabla/triggers de tipo de cambio y user_version = 1
    with db.conexion() as conn:
        conn.executescript(
            "DROP TRIGGER trg_tc_no_update; DROP TRIGGER trg_tc_no_delete; DROP INDEX idx_tc_moneda; "
            "DROP TABLE tipos_cambio; PRAGMA user_version = 1;"
        )
    cx = sqlite3.connect(ruta)
    antes = {t: [tuple(r) for r in cx.execute(f"SELECT * FROM {t} ORDER BY 1")]
             for t in ("historial_ejercicios", "versiones_modelo", "usuarios", "auditoria")}
    assert cx.execute("PRAGMA user_version").fetchone()[0] == 1
    cx.close()

    DatabaseManager(ruta)
    DatabaseManager(ruta)  # idempotente
    cx = sqlite3.connect(ruta)
    despues = {t: [tuple(r) for r in cx.execute(f"SELECT * FROM {t} ORDER BY 1")] for t in antes}
    assert despues == antes
    assert cx.execute("PRAGMA user_version").fetchone()[0] == 2
    assert cx.execute("SELECT COUNT(*) FROM sqlite_master WHERE name IN ('tipos_cambio','trg_tc_no_update','trg_tc_no_delete','idx_tc_moneda')").fetchone()[0] == 4
    cx.close()
    assert list(tmp_path.glob("v1.db.bak-*")) == []  # v1 -> v2 solo añade tablas: sin copia
    assert admin.usuario_id > 0


# ---------------------------------------------------------------------------
# Exportaciones
# ---------------------------------------------------------------------------

def _tc(id_: int = 1, tasa: str = "3.75", moneda: str = "USD") -> TipoCambio:
    return TipoCambio(moneda, _D(tasa), "2026-12-04 09:30:00", "admin", id_)


def _volcado(wb) -> dict:
    buf = io.BytesIO()
    wb.save(buf)  # mismo recorrido que el golden: guardar y releer (descarta celdas vacías)
    wb = load_workbook(io.BytesIO(buf.getvalue()))
    d = {ws.title: [[c.value, c.number_format, c.font.b, c.fill.start_color.rgb]
                    for row in ws.iter_rows() for c in row if c.value is not None] for ws in wb}
    d["_merged"] = {ws.title: sorted(str(m) for m in ws.merged_cells.ranges) for ws in wb}
    d["_widths"] = {ws.title: {k: v.width for k, v in ws.column_dimensions.items()} for ws in wb}
    return json.loads(json.dumps(d, ensure_ascii=False, default=str))


def test_excel_sin_tipo_cambio_es_identico_al_comportamiento_anterior():
    paquete, reporte = _caso_completo_export()
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))  # generado ANTES de añadir el parámetro
    assert _volcado(generar_workbook_excel(paquete, reporte)) == golden
    assert _volcado(generar_workbook_excel(paquete, reporte, None)) == golden
    wb = load_workbook(io.BytesIO(exportar_excel_bytes(paquete, reporte, None)))
    assert wb.sheetnames == HOJAS_EXCEL


def test_excel_con_tipo_cambio_agrega_hoja_equivalente():
    paquete, reporte = _caso_completo_export()
    tc = _tc()
    wb = load_workbook(io.BytesIO(exportar_excel_bytes(paquete, reporte, tc)))
    assert wb.sheetnames == [*HOJAS_EXCEL, "Equivalente USD"]
    # las 8 hojas originales no cambian
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    vol = _volcado(generar_workbook_excel(paquete, reporte, tc))
    for hoja in HOJAS_EXCEL:
        assert vol[hoja] == golden[hoja]
    ws = wb["Equivalente USD"]
    celdas = [c.value for row in ws.iter_rows() for c in row if c.value is not None]
    assert any("1 USD = S/ 3.7500 (registrado 2026-12-04 por admin)" in str(v) for v in celdas)
    assert "Equivalente USD" in celdas
    total_activo = paquete.balance_final.total_activo
    esperado = float(convertir_desde_pen(total_activo, _D("3.75")))
    filas = {r[0].value: r for r in ws.iter_rows() if r[0].value}
    assert filas["Total activo"][1].value == float(total_activo)
    assert filas["Total activo"][2].value == esperado


def test_pdf_sin_tipo_cambio_identico_y_con_tipo_cambio_agrega_seccion():
    paquete, reporte = _caso_completo_export()
    rl_config.invariant = 1
    try:
        base = exportar_pdf_bytes(paquete, reporte)
        assert exportar_pdf_bytes(paquete, reporte, None) == base
        con = exportar_pdf_bytes(paquete, reporte, _tc())
    finally:
        rl_config.invariant = 0
    assert con.startswith(b"%PDF-") and con != base and len(con) > len(base)


def test_clave_de_cache_cambia_con_moneda_y_tasa():
    base = "abc123"
    assert huella_con_tipo_cambio(base, None) == base
    k1 = huella_con_tipo_cambio(base, _tc(1, "3.75"))
    assert k1 != base
    assert huella_con_tipo_cambio(base, _tc(2, "3.80")) != k1  # nueva tasa (otro id)
    assert huella_con_tipo_cambio(base, _tc(1, "3.75", "EUR")) != k1  # otra moneda
    assert huella_con_tipo_cambio(base, _tc(1, "3.75")) == k1  # estable


def test_cache_de_exportacion_no_sirve_archivo_obsoleto():
    from contabilidad.ui import background

    paquete, reporte = _caso_completo_export()
    a = background.obtener_excel_bytes("h-cache", paquete, reporte, _tc(1, "3.75"))
    b = background.obtener_excel_bytes("h-cache", paquete, reporte, _tc(2, "5.00"))
    sin = background.obtener_excel_bytes("h-cache", paquete, reporte)

    def total(bs):
        ws = load_workbook(io.BytesIO(bs))
        return ws[ws.sheetnames[-1]]

    assert load_workbook(io.BytesIO(a)).sheetnames[-1] == "Equivalente USD"
    ws_a, ws_b = total(a), total(b)
    val = lambda ws: {r[0].value: r[2].value for r in ws.iter_rows() if r[0].value}["Total activo"]  # noqa: E731
    assert val(ws_a) != val(ws_b)
    assert load_workbook(io.BytesIO(sin)).sheetnames == HOJAS_EXCEL


# ---------------------------------------------------------------------------
# UI (AppTest)
# ---------------------------------------------------------------------------

def _app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, nombre: str) -> AppTest:
    monkeypatch.setenv("CONTABILIDAD_DB_PATH", str(tmp_path / f"{nombre}.db"))
    monkeypatch.setenv("CONTABILIDAD_MODELS_DIR", str(tmp_path / f"models_{nombre}"))
    return AppTest.from_file(RUTA_APP, default_timeout=30)


def _textos(at: AppTest) -> str:
    return " ".join(
        [m.value for m in at.markdown] + [c.value for c in at.caption] + [s.value for s in at.success]
        + [i.value for i in at.info]
    )


def test_apptest_admin_ve_formulario_registra_y_el_sidebar_lo_muestra(tmp_path, monkeypatch):
    at = _app(tmp_path, monkeypatch, "tc_admin")
    login_apptest(at, tmp_path, "admin")
    at.run()
    assert not at.exception
    assert "Tipo de cambio vigente" not in " ".join(m.value for m in at.sidebar.markdown)  # sin tasas: no aparece
    assert any("Tipo de cambio" in o for o in at.radio(key="nav_radio").options)
    at.radio(key="nav_radio").set_value("tipo_cambio").run()
    assert not at.exception
    assert "btn_tc_registrar" in {b.key for b in at.button}
    assert at.button(key="btn_tc_registrar").disabled
    at.selectbox(key="tc_moneda").select("USD")
    at.text_input(key="tc_tasa").set_value("3,75").run()
    assert "Se registrará: **1 USD = S/ 3.7500**" in " ".join(i.value for i in at.info)
    at.button(key="btn_tc_registrar").click().run()
    assert not at.exception and not at.error
    assert any("1 USD = S/ 3.7500" in s.value for s in at.success)
    assert at.text_input(key="tc_tasa").value == ""
    html_side = " ".join(m.value for m in at.sidebar.markdown)
    assert "Tipo de cambio vigente" in html_side and "3.7500" in html_side and "USD" in html_side
    vig = TipoCambioRepository(DatabaseManager(tmp_path / "tc_admin.db")).vigentes(
        actor=crear_usuarios_y_actor(DatabaseManager(tmp_path / "tc_admin.db"), "admin")
    )
    assert vig["USD"].tasa == _D("3.75")
    # tasa inválida: botón deshabilitado y aviso
    at.text_input(key="tc_tasa").set_value("abc").run()
    assert at.button(key="btn_tc_registrar").disabled and at.warning


def test_apptest_empleado_ve_la_pagina_solo_lectura_sin_formulario(tmp_path, monkeypatch):
    db = DatabaseManager(tmp_path / "tc_emp.db")
    admin = crear_usuarios_y_actor(db, "admin")
    TipoCambioRepository(db).registrar(actor=admin, moneda="USD", tasa=_D("3.75"))
    at = _app(tmp_path, monkeypatch, "tc_emp")
    login_apptest(at, tmp_path, "empleado")
    at.run()
    assert "3.7500" in " ".join(m.value for m in at.sidebar.markdown)
    at.radio(key="nav_radio").set_value("tipo_cambio").run()
    assert not at.exception
    claves = {b.key for b in at.button} | {t.key for t in at.text_input}
    assert not ({"btn_tc_registrar", "tc_tasa", "tc_nota", "tc_moneda"} & claves)
    assert not at.selectbox(key="tc_filtro_moneda").disabled
    assert any("Solo el administrador" in c.value for c in at.caption)
    assert len(at.dataframe) >= 2  # vigentes + historial


def test_apptest_empleado_forzado_a_pagina_tc_sigue_el_recheck_de_permisos(tmp_path, monkeypatch):
    # El rol se relee de la BD: si el usuario pierde el permiso (desactivado), la página no se sirve.
    db = DatabaseManager(tmp_path / "tc_forz.db")
    admin = crear_usuarios_y_actor(db, "admin")
    TipoCambioRepository(db).registrar(actor=admin, moneda="USD", tasa=_D("3.75"))
    at = _app(tmp_path, monkeypatch, "tc_forz")
    login_apptest(at, tmp_path, "empleado")
    at.run()
    at.session_state["navegar_a"] = "tipo_cambio"
    at.run()
    assert not at.exception and at.radio(key="nav_radio").value == "tipo_cambio"
    assert "btn_tc_registrar" not in {b.key for b in at.button}
    # Sin sesión válida: la puerta de login impide ver la página
    at2 = _app(tmp_path, monkeypatch, "tc_forz")
    at2.session_state["nav_radio"] = "tipo_cambio"
    at2.run()
    assert not at2.exception and "btn_tc_registrar" not in {b.key for b in at2.button}


def _generar_caso(at: AppTest) -> None:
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


def test_apptest_selector_de_equivalente_en_estados_e_historial(tmp_path, monkeypatch):
    at = _app(tmp_path, monkeypatch, "tc_est")
    admin = login_apptest(at, tmp_path, "admin")
    _generar_caso(at)
    at.radio(key="nav_radio").set_value("estados").run()
    assert not at.exception
    # Sin tasas registradas: solo 'Solo PEN'
    assert list(at.selectbox(key="sel_moneda_equivalente").options) == ["Solo PEN"]
    html_pen = " ".join(m.value for m in at.markdown)
    assert "Equivalente" not in html_pen

    db = DatabaseManager(tmp_path / "tc_est.db")
    TipoCambioRepository(db).registrar(actor=admin, moneda="USD", tasa=_D("3.75"))
    at.run()
    assert list(at.selectbox(key="sel_moneda_equivalente").options) == ["Solo PEN", "USD"]
    assert at.selectbox(key="sel_moneda_equivalente").value == "Solo PEN"
    assert "Equivalente" not in " ".join(m.value for m in at.markdown)  # por defecto: igual que antes

    at.selectbox(key="sel_moneda_equivalente").select("USD").run()
    assert not at.exception
    assert at.session_state["moneda_equivalente"] == "USD"
    textos = " ".join(m.value for m in at.markdown) + " ".join(c.value for c in at.caption)
    assert textos.count("Equivalente USD") >= 3  # balance final, EGP y flujo
    assert "Tipo de cambio: 1 USD = S/ 3.7500 (registrado " in textos and "por admin_test)" in textos
    # el valor mostrado sale de convertir_desde_pen: 46,000 / 3.75 = 12,266.67
    assert "12,266.67" in textos

    # La selección persiste al cambiar de página y se ofrece también en el Historial
    at.radio(key="nav_radio").set_value("historial").run()
    assert not at.exception
    assert at.selectbox(key="sel_moneda_equivalente").value == "USD"
    textos_h = " ".join(m.value for m in at.markdown) + " ".join(c.value for c in at.caption)
    assert "Equivalente USD" in textos_h and "Tipo de cambio: 1 USD = S/ 3.7500" in textos_h

    # Volver a 'Solo PEN' restablece el HTML original
    at.selectbox(key="sel_moneda_equivalente").select("Solo PEN").run()
    assert "Equivalente USD" not in " ".join(m.value for m in at.markdown)
