"""Pruebas unitarias y de humo UI de la FASE 3: Interfaz, edición y Cuentas T en vivo."""

from decimal import Decimal
from pathlib import Path
import pytest
from streamlit.testing.v1 import AppTest

from conftest import login_apptest

from contabilidad.domain import (
    PartidaDobleError,
    ReglaContableError,
)
from contabilidad.engine import (
    construir_cuentas_t,
    construir_saldos_iniciales,
    crear_asiento_compra_mercaderias,
    crear_asiento_venta,
)
from contabilidad.ui import (
    EstadoOperacionUI,
    SesionCaso,
    asiento_a_filas,
    validar_filas_editadas,
)


# ---------------------------------------------------------------------------
# 1. Cuentas T en vivo (SI, confirmadas, borrador y exclusión de 59)
# ---------------------------------------------------------------------------

def test_construir_cuentas_t_si_confirmados_borrador_y_omision_59():
    saldos = construir_saldos_iniciales(
        [
            {"descripcion": "Efectivo", "cuenta_codigo": "10", "monto": "10000"},
            {"descripcion": "Depreciación acumulada", "cuenta_codigo": "39", "monto": "1000"},
            {"descripcion": "Resultados acumulados", "cuenta_codigo": "59", "monto": "2000"},
        ],
        despejar_capital=True,
    )
    asiento1 = crear_asiento_compra_mercaderias(
        numero_operacion=1,
        monto="1000",
        incluye_igv=False,
        efectivo_explicito=True,
    )
    asiento_borrador = crear_asiento_venta(
        numero_operacion=2,
        monto="2000",
        incluye_igv=False,
        efectivo_explicito=True,
    )

    cuentas_t = construir_cuentas_t(
        saldos,
        [asiento1],
        lineas_borrador=asiento_borrador.lineas,
        referencia_borrador="②",
    )
    mapa = {c.cuenta_codigo: c for c in cuentas_t}

    # La cuenta 59 jamás aparece como Cuenta T
    assert "59" not in mapa
    assert mapa["39"].haber[0].referencia == "SI (B)"
    assert mapa["39"].lado_saldo == "ACREEDOR"

    # Las cuentas de tránsito 60 y 61 quedan saldadas en 0.00
    assert mapa["60"].saldo_final == Decimal("0.00")
    assert mapa["60"].lado_saldo == "SALDADO"
    assert mapa["61"].saldo_final == Decimal("0.00")

    # La cuenta 10 incluye SI (A) + ① (Haber 1180) + ② * (Debe 2360 borrador)
    cta_10 = mapa["10"]
    assert cta_10.total_debe == Decimal("12360.00")
    assert cta_10.total_haber == Decimal("1180.00")
    assert cta_10.saldo_final == Decimal("11180.00")
    assert any(m.es_borrador and m.referencia == "② *" for m in cta_10.debe)


# ---------------------------------------------------------------------------
# 2. Validación en vivo de tabla editable
# ---------------------------------------------------------------------------

def test_validar_filas_editadas_partida_doble_y_reglas_pcge():
    # Válido
    val_ok = validar_filas_editadas(
        [
            {"codigo": "63", "debe": 500, "haber": 0, "explicacion": "Servicio publicidad"},
            {"codigo": "40", "debe": 90, "haber": 0, "explicacion": "IGV 18%"},
            {"codigo": "10", "debe": 0, "haber": 590, "explicacion": "Pago contado"},
        ],
        numero_operacion=1,
        glosa="Publicidad pagada",
    )
    assert val_ok.esta_cuadrado is True
    assert val_ok.asiento_valido is not None
    assert val_ok.total_debe == Decimal("590.00")

    # Descuadrado
    val_bad = validar_filas_editadas(
        [
            {"codigo": "63", "debe": 500, "haber": 0, "explicacion": "Servicio"},
            {"codigo": "10", "debe": 0, "haber": 400, "explicacion": "Pago incompleto"},
        ],
        numero_operacion=1,
        glosa="Descuadrado",
    )
    assert val_bad.esta_cuadrado is False
    assert val_bad.diferencia == Decimal("100.00")
    assert any("descuadrado" in e.lower() for e in val_bad.errores)

    # Cuentas prohibidas (75, 59, 90) y sin explicación
    val_reglas = validar_filas_editadas(
        [
            {"codigo": "75", "debe": 0, "haber": 100, "explicacion": "Prohibida"},
            {"codigo": "59", "debe": 100, "haber": 0, "explicacion": "Sin T"},
            {"codigo": "10", "debe": 100, "haber": 0, "explicacion": ""},
        ],
        numero_operacion=1,
        glosa="Errores de reglas",
    )
    assert val_reglas.esta_cuadrado is False
    assert len(val_reglas.errores) >= 3


# ---------------------------------------------------------------------------
# 3. Flujo de SesionCaso: Confirmar, Editar, Rechazar y Cuentas T en vivo
# ---------------------------------------------------------------------------

def test_sesion_caso_edicion_confirmacion_rechazo_y_cuentas_t_en_vivo():
    enunciado = (
        "① Se compra mercaderías por S/ 1,000 añadir IGV.\n"
        "② Se paga publicidad por S/ 300 más IGV en efectivo.\n"
        "③ Operación excluida por S/ 200.\n"
        "④ Se vende mercaderías por S/ 2,000 añadir IGV en efectivo."
    )
    sesion = SesionCaso.cargar_desde_enunciado(
        titulo="Caso UI Fase 3",
        enunciado=enunciado,
        texto_excluidas="③",
        items_saldos_iniciales=[
            {"descripcion": "Efectivo", "cuenta_codigo": "10", "monto": "10000"},
        ],
        despejar_capital=True,
    )
    assert sesion.total_n == 4
    assert sesion.total_e == 1
    assert sesion.total_m == 3
    assert sesion.items[2].estado == EstadoOperacionUI.EXCLUIDA

    # Confirmar operación ① sin cambios
    item0 = sesion.items[0]
    sesion.confirmar_operacion(0, item0.filas_editables, item0.glosa_editable)
    assert item0.estado == EstadoOperacionUI.CONFIRMADA
    assert item0.fue_editado is False

    # Editar operación ② (índice 1): cambiar monto de 300 a 500 (+ IGV 90 = 590) y agregar línea
    filas_editadas_2 = [
        {"codigo": "63", "debe": 500.0, "haber": 0.0, "explicacion": "Publicidad corregida"},
        {"codigo": "40", "debe": 90.0, "haber": 0.0, "explicacion": "IGV 18% de 500"},
        {"codigo": "10", "debe": 0.0, "haber": 590.0, "explicacion": "Pago contado corregido"},
    ]
    # Verificar fallo si está descuadrado al intentar confirmar
    with pytest.raises(PartidaDobleError):
        sesion.confirmar_operacion(1, filas_editadas_2[:2], "Incompleto")

    asiento_2 = sesion.confirmar_operacion(1, filas_editadas_2, "Publicidad editada")
    assert asiento_2.referencia == "②"
    assert sesion.items[1].fue_editado is True

    # Las Cuentas T deben reflejar los S/ 500 en la cuenta 63 y S/ 590 en salida de la 10
    cuentas_t = {c.cuenta_codigo: c for c in sesion.cuentas_t_en_vivo()}
    assert cuentas_t["63"].saldo_final == Decimal("500.00")
    assert cuentas_t["10"].total_haber == Decimal("1180.00") + Decimal("590.00")

    # Rechazar operación ④ (índice 3) -> no aparece en Cuentas T confirmadas
    sesion.rechazar_operacion(3)
    assert sesion.items[3].estado == EstadoOperacionUI.RECHAZADA
    assert "70" not in {c.cuenta_codigo for c in sesion.cuentas_t_en_vivo()}

    # Reabrir operación ④ con Editar y luego confirmarla
    sesion.habilitar_edicion(3)
    assert sesion.items[3].estado == EstadoOperacionUI.EDITANDO
    filas_4 = asiento_a_filas(sesion.items[3].asiento_sugerido)
    sesion.confirmar_operacion(3, filas_4, sesion.items[3].glosa_editable)
    assert sesion.total_confirmadas == 3
    assert "70" in {c.cuenta_codigo for c in sesion.cuentas_t_en_vivo()}

    # No se permite confirmar ni editar operación excluida
    with pytest.raises(ReglaContableError):
        sesion.habilitar_edicion(2)


# ---------------------------------------------------------------------------
# 4. Prueba de humo UI con Streamlit AppTest
# ---------------------------------------------------------------------------

def test_streamlit_apptest_flujo_ingreso_y_confirmacion(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("CONTABILIDAD_DB_PATH", str(tmp_path / "apptest.db"))
    monkeypatch.setenv("CONTABILIDAD_MODELS_DIR", str(tmp_path / "models"))
    ruta_app = Path(__file__).resolve().parents[1] / "app.py"
    at = AppTest.from_file(ruta_app, default_timeout=15)
    login_apptest(at, tmp_path, "admin")
    at.run()
    assert not at.exception

    # Ingresar enunciado y exclusiones en pantalla 1
    at.text_area(key="input_enunciado").set_value(
        "① Se compra mercaderías por S/ 2,000 añadir IGV.\n"
        "② Se paga publicidad por S/ 400 más IGV en efectivo.\n"
        "③ Operación promocional por S/ 300 que se excluye del ejercicio.\n"
        "④ Se vende mercaderías por S/ 5,000 añadir IGV al contado; costo de ventas S/ 2,800."
    ).run()
    at.text_input(key="input_excluidas").set_value("③").run()
    assert not at.exception
    assert "mercaderías" in at.text_area(key="input_enunciado").value.lower()

    # Procesar enunciado e ir a pantalla 2 de confirmación
    at.button(key="btn_procesar_caso").click().run()
    assert not at.exception
    assert at.session_state["pagina_activa"] == "confirmacion"

    # Deben mostrarse los botones Confirmar, Editar y Rechazar
    assert at.button(key="btn_confirmar_0") is not None
    assert at.button(key="btn_editar_0") is not None
    assert at.button(key="btn_rechazar_0") is not None

    # Confirmar la primera operación en la UI y verificar avance de confirmadas
    at.button(key="btn_confirmar_0").click().run()
    assert not at.exception
    sesion = at.session_state["sesion_caso"]
    assert sesion.total_confirmadas == 1
    assert sesion.items[0].estado == EstadoOperacionUI.CONFIRMADA
