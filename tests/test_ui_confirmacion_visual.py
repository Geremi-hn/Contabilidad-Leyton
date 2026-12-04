"""Pruebas del rediseño visual de confirmación, explicación didáctica y entrada directa."""

from decimal import Decimal
from pathlib import Path
import pytest
from streamlit.testing.v1 import AppTest

from conftest import crear_usuarios_y_actor, login_apptest

from contabilidad.ml.hybrid import MotorAprendizajeHibrido
from contabilidad.nlp.rules import procesar_enunciado
from contabilidad.ui.explicacion import (
    construir_explicacion_montos,
    obtener_subtitulo_fuente,
)
from contabilidad.ui.state import EstadoOperacionUI, SesionCaso


def test_extraccion_y_asiento_frase_captura_con_espacio_y_s_punto():
    frase = "Se compran S/. 10 000 (añadir el IGV) de mercaderías.50% al contado y 50% al crédito."
    res = procesar_enunciado(frase)[0]
    assert res.datos_extraidos.monto_principal == Decimal("10000")
    assert res.asiento is not None
    assert len(res.asiento.lineas) == 8
    assert res.asiento.total_debe == Decimal("31800.00")
    assert res.asiento.total_haber == Decimal("31800.00")

    lineas_map = [(l.cuenta_codigo, l.debe, l.haber) for l in res.asiento.lineas]
    assert ("20", Decimal("10000.00"), Decimal("0.00")) in lineas_map
    assert ("40", Decimal("1800.00"), Decimal("0.00")) in lineas_map
    assert ("60", Decimal("10000.00"), Decimal("0.00")) in lineas_map
    assert ("61", Decimal("10000.00"), Decimal("0.00")) in lineas_map
    assert ("60", Decimal("0.00"), Decimal("10000.00")) in lineas_map
    assert ("61", Decimal("0.00"), Decimal("10000.00")) in lineas_map
    assert ("10", Decimal("0.00"), Decimal("5900.00")) in lineas_map
    assert ("42", Decimal("0.00"), Decimal("5900.00")) in lineas_map


def test_ignora_numeracion_inicial_en_operacion_1_por_1():
    sesion = SesionCaso.crear_vacia()
    i1 = sesion.agregar_operacion_texto(
        "1. Se compran S/. 10 000 (añadir el IGV) de mercaderías.50% al contado y 50% al crédito."
    )
    i2 = sesion.agregar_operacion_texto("2. Se pagan planillas por S/. 10.000")
    assert sesion.items[i1].asiento_sugerido is not None
    assert sesion.items[i1].asiento_sugerido.total_debe == Decimal("31800.00")
    assert sesion.items[i2].asiento_sugerido is not None
    assert sesion.items[i2].asiento_sugerido.total_debe == Decimal("10000.00")


def test_explicacion_montos_genera_vinetas_completas():
    frase = "Se compran S/. 10 000 (añadir el IGV) de mercaderías.50% al contado y 50% al crédito."
    sesion = SesionCaso.crear_vacia(titulo="Caso Foto", fecha_caso="31/12/2026")
    idx = sesion.agregar_operacion_texto(frase)
    item = sesion.items[idx]
    assert item.asiento_sugerido is not None

    vinetas = construir_explicacion_montos(item, item.asiento_sugerido.lineas)
    texto_completo = "\n".join(vinetas)

    assert "20 Mercaderías" in texto_completo
    assert "10,000.00" in texto_completo
    assert "1,800.00" in texto_completo
    assert "11,800.00" in texto_completo
    assert "50%" in texto_completo
    assert "5,900.00" in texto_completo
    assert "60" in texto_completo and "61" in texto_completo
    assert obtener_subtitulo_fuente("REGLAS", "v000") == "Armado con las reglas de tu profesor."


def test_sesion_vacia_agregar_y_confirmar_con_o_sin_aprendizaje(tmp_path: Path):
    motor = MotorAprendizajeHibrido(
        db_path=tmp_path / "ui_test.db",
        models_dir=tmp_path / "models",
    )
    sesion = SesionCaso.crear_vacia(fecha_caso="31/12/2026")
    idx1 = sesion.agregar_operacion_texto(
        "Se compran S/. 10 000 (añadir el IGV) de mercaderías.50% al contado y 50% al crédito.",
        motor=motor,
    )
    assert idx1 == 0
    assert sesion.total_m == 1

    # Confirmar con aprender=False no debe guardar ejemplo en memoria
    item1 = sesion.items[0]
    sesion.confirmar_operacion(0, item1.filas_editables, item1.glosa_editable, motor=motor, aprender=False)
    assert item1.estado == EstadoOperacionUI.CONFIRMADA
    assert len(motor.listar_ejemplos()) == 0

    # Agregar otra operación y confirmar con aprender=True sí guarda ejemplo
    idx2 = sesion.agregar_operacion_texto(
        "Se vende mercaderías por S/ 5,000 añadir IGV al contado; costo de ventas S/ 2,800.",
        motor=motor,
    )
    assert idx2 == 1
    item2 = sesion.items[1]
    sesion.confirmar_operacion(1, item2.filas_editables, item2.glosa_editable, motor=motor, aprender=True,
                            actor=crear_usuarios_y_actor(motor.db, "empleado"))
    assert len(motor.listar_ejemplos()) == 1


def test_apptest_clasificacion_directa_y_confirmacion(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("CONTABILIDAD_DB_PATH", str(tmp_path / "apptest_directa.db"))
    monkeypatch.setenv("CONTABILIDAD_MODELS_DIR", str(tmp_path / "models_directa"))
    ruta_app = Path(__file__).resolve().parents[1] / "app.py"
    at = AppTest.from_file(ruta_app, default_timeout=15)
    login_apptest(at, tmp_path, "admin")
    at.run()
    assert not at.exception

    # Ir directo a la vista de clasificación / confirmación
    at.button(key="btn_ir_confirmacion_directa").click().run()
    assert not at.exception
    assert at.session_state["pagina_activa"] == "confirmacion"

    # Escribir operación de la captura y clasificarla
    at.text_area(key="txt_op_directa").set_value(
        "Se compran S/. 10 000 (añadir el IGV) de mercaderías.50% al contado y 50% al crédito."
    ).run()
    at.button(key="btn_clasificar_directa").click().run()
    assert not at.exception

    sesion = at.session_state["sesion_caso"]
    assert len(sesion.items) == 1
    assert sesion.items[0].asiento_sugerido is not None
    assert sesion.items[0].asiento_sugerido.total_debe == Decimal("31800.00")

    # Confirmar y registrar
    at.button(key="btn_confirmar_0").click().run()
    assert not at.exception
    assert sesion.items[0].estado == EstadoOperacionUI.CONFIRMADA


def test_apptest_flujo_paso_a_paso_balance_inicial_1_por_1_y_generacion_manual(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("CONTABILIDAD_DB_PATH", str(tmp_path / "apptest_3pasos.db"))
    monkeypatch.setenv("CONTABILIDAD_MODELS_DIR", str(tmp_path / "models_3pasos"))
    ruta_app = Path(__file__).resolve().parents[1] / "app.py"
    at = AppTest.from_file(ruta_app, default_timeout=15)
    login_apptest(at, tmp_path, "admin")
    at.run()
    assert not at.exception

    # Paso 1: agregar cuentas del Balance Inicial cuenta por cuenta (10=85000, 50=85000)
    at.text_input(key="bi_cod_nuevo").set_value("10").run()
    at.number_input(key="bi_monto_nuevo").set_value(85000.0).run()
    at.button(key="btn_agregar_cuenta_bi").click().run()
    assert not at.exception

    at.text_input(key="bi_cod_nuevo").set_value("50").run()
    at.number_input(key="bi_monto_nuevo").set_value(85000.0).run()
    at.button(key="btn_agregar_cuenta_bi").click().run()
    assert not at.exception

    # Finalizar Balance Inicial -> pasa a Paso 2 listo para ingresar operaciones 1 por 1
    at.button(key="btn_finalizar_bi").click().run()
    assert not at.exception
    assert at.session_state["pagina_activa"] == "confirmacion"
    sesion = at.session_state["sesion_caso"]
    assert sesion.balance_inicial_finalizado is True
    assert len(sesion.items) == 0

    # Paso 2: ingresar Operación 1 por 1 y confirmar
    at.text_input(key="txt_nueva_op_1a1").set_value(
        "Se compran S/. 10 000 (añadir el IGV) de mercaderías. 50% al contado y 50% al crédito."
    ).run()
    at.button(key="btn_agregar_op_1a1").click().run()
    assert not at.exception
    sesion = at.session_state["sesion_caso"]
    assert len(sesion.items) == 1
    assert sesion.items[0].asiento_sugerido.total_debe == Decimal("31800.00")

    at.button(key="btn_confirmar_0").click().run()
    assert not at.exception
    assert at.session_state["sesion_caso"].total_confirmadas == 1
    assert at.session_state["sesion_caso"].estados_generados is False

    # Paso 3: generar Balance Final, EGP, Flujo y Ratios manualmente
    at.button(key="btn_generar_reportes_finales").click().run()
    assert not at.exception
    assert at.session_state["pagina_activa"] == "estados"
    assert at.session_state["sesion_caso"].estados_generados is True


def test_fracciones_en_texto_pago_credito_y_saldos():
    # Cuarta parte al contado (25%) y resto al crédito (75%)
    r1 = procesar_enunciado(
        "Se compran mercaderías por S/ 10,000 añadir IGV, la cuarta parte al contado y el resto al crédito."
    )[0]
    assert r1.asiento is not None
    mapa1 = {l.cuenta_codigo: (l.debe, l.haber) for l in r1.asiento.lineas}
    # Total con IGV = 11,800 -> 25% = 2,950 (cta 10), 75% = 8,850 (cta 42)
    assert mapa1["10"] == (Decimal("0.00"), Decimal("2950.00"))
    assert mapa1["42"] == (Decimal("0.00"), Decimal("8850.00"))

    # Cuarta parte al crédito (25% crédito -> 75% efectivo)
    r2 = procesar_enunciado(
        "Se vende mercaderías por S/ 10,000 sin IGV, la cuarta parte al crédito y el resto en efectivo."
    )[0]
    assert r2.asiento is not None
    mapa2 = {l.cuenta_codigo: (l.debe, l.haber) for l in r2.asiento.lineas}
    assert mapa2["10"] == (Decimal("7500.00"), Decimal("0.00"))
    assert mapa2["12"] == (Decimal("2500.00"), Decimal("0.00"))

    # Fracción numérica 3/4 y cobro de tercera parte / mitad de CxC
    r3 = procesar_enunciado(
        "Se venden mercaderías por S/ 8,000 sin IGV, 3/4 en efectivo y el resto al crédito, cuyo costo es la mitad."
    )[0]
    assert r3.asiento is not None
    mapa3 = {l.cuenta_codigo: (l.debe, l.haber) for l in r3.asiento.lineas}
    assert mapa3["10"] == (Decimal("6000.00"), Decimal("0.00"))
    assert mapa3["12"] == (Decimal("2000.00"), Decimal("0.00"))
    assert mapa3["69"] == (Decimal("4000.00"), Decimal("0.00"))


def test_apptest_quitar_fila_sin_excepcion_y_eliminar_operacion(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("CONTABILIDAD_DB_PATH", str(tmp_path / "apptest_edit_del.db"))
    monkeypatch.setenv("CONTABILIDAD_MODELS_DIR", str(tmp_path / "models_edit_del"))
    ruta_app = Path(__file__).resolve().parents[1] / "app.py"
    at = AppTest.from_file(ruta_app, default_timeout=15)
    login_apptest(at, tmp_path, "admin")
    at.run()
    assert not at.exception

    at.button(key="btn_ir_confirmacion_directa").click().run()
    at.text_area(key="txt_op_directa").set_value("Se pagan planillas por S/ 5,000 en efectivo.").run()
    at.button(key="btn_clasificar_directa").click().run()
    assert not at.exception

    # Agregar una línea que descuadra el asiento y luego quitarla: NO debe lanzar excepción Streamlit
    at.text_input(key="ed_cta_0_0_0").set_value("63").run()
    at.number_input(key="ed_monto_0_0_0").set_value(100.0).run()
    at.button(key="btn_add_line_0").click().run()
    assert not at.exception
    assert len(at.session_state["sesion_caso"].items[0].filas_editables) == 3

    # Quitar esa fila recién agregada -> debe volver a cuadrar sin error ni traceback
    at.button(key="btn_del_line_0").click().run()
    assert not at.exception
    assert len(at.session_state["sesion_caso"].items[0].filas_editables) == 2

    # Eliminar la operación por completo
    at.button(key="btn_eliminar_op_0").click().run()
    assert not at.exception
    assert len(at.session_state["sesion_caso"].items) == 0


def test_apptest_historial_guarda_consulta_y_elimina_ejercicio(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("CONTABILIDAD_DB_PATH", str(tmp_path / "apptest_hist.db"))
    monkeypatch.setenv("CONTABILIDAD_MODELS_DIR", str(tmp_path / "models_hist"))
    ruta_app = Path(__file__).resolve().parents[1] / "app.py"
    at = AppTest.from_file(ruta_app, default_timeout=15)
    login_apptest(at, tmp_path, "admin")
    at.run()
    assert not at.exception

    # Paso 1: Balance Inicial (10=50000, 50=50000)
    at.text_input(key="bi_cod_nuevo").set_value("10").run()
    at.number_input(key="bi_monto_nuevo").set_value(50000.0).run()
    at.button(key="btn_agregar_cuenta_bi").click().run()
    at.text_input(key="bi_cod_nuevo").set_value("50").run()
    at.number_input(key="bi_monto_nuevo").set_value(50000.0).run()
    at.button(key="btn_agregar_cuenta_bi").click().run()
    at.button(key="btn_finalizar_bi").click().run()

    # Paso 2: 1 operación confirmada
    at.text_input(key="txt_nueva_op_1a1").set_value("Se pagan planillas por S/ 4,000 en efectivo.").run()
    at.button(key="btn_agregar_op_1a1").click().run()
    at.button(key="btn_confirmar_0").click().run()

    # Paso 3: Generar Balance Final (esto guarda automáticamente en el historial)
    at.button(key="btn_generar_reportes_finales").click().run()
    assert not at.exception
    assert at.session_state["sesion_caso"].historial_id is not None

    # Paso 4: Abrir Historial y verificar que el ejercicio aparece y puede eliminarse sin error
    at.radio(key="nav_radio").set_value("historial").run()
    assert not at.exception
    assert at.button(key="btn_hist_cargar") is not None
    assert at.button(key="btn_hist_eliminar") is not None

    at.button(key="btn_hist_eliminar").click().run()
    assert not at.exception



