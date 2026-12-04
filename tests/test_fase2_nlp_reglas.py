"""Pruebas unitarias de la FASE 2: Lectura del texto y generación automática de asientos."""

from decimal import Decimal
import pytest

from contabilidad.domain import (
    ActividadFlujo,
    CasoContable,
    CategoriaSupuesto,
    ReglaContableError,
)
from contabilidad.engine import construir_saldos_iniciales
from contabilidad.nlp import (
    ModalidadPago,
    ModoIGV,
    TipoOperacion,
    extraer_datos,
    parsear_excluidas,
    parsear_numero_monetario,
    procesar_enunciado,
    separar_enunciado,
)


# ---------------------------------------------------------------------------
# 1. Segmentación del enunciado y exclusiones
# ---------------------------------------------------------------------------

def test_parsear_excluidas_formatos_varios():
    assert parsear_excluidas("") == []
    assert parsear_excluidas("⑧, ⑨, ⑩") == [8, 9, 10]
    assert parsear_excluidas("8-10, 12") == [8, 9, 10, 12]
    assert parsear_excluidas("②–④") == [2, 3, 4]


def test_separar_enunciado_circulos_lista_y_frase_suelta():
    enunciado_circulos = (
        "① Se compra mercaderías por S/ 1,000 más IGV.\n"
        "② Se vende mercaderías por S/ 2,000.\n"
        "③ Se paga planilla por S/ 800."
    )
    ops = separar_enunciado(enunciado_circulos, excluidas=[2])
    assert [o.numero_original for o in ops] == [1, 2, 3]
    assert [o.excluida for o in ops] == [False, True, False]
    assert ops[2].simbolo_ref == "③"

    enunciado_lista = "1. Compra de mercaderías por 500.\n2. Venta de mercaderías por 900."
    ops_lista = separar_enunciado(enunciado_lista)
    assert len(ops_lista) == 2
    assert ops_lista[0].texto.startswith("Compra")

    ops_suelta = separar_enunciado("Se paga publicidad por S/ 400 más IGV")
    assert len(ops_suelta) == 1
    assert ops_suelta[0].numero_original == 1

    with pytest.raises(ReglaContableError):
        separar_enunciado("   ")


# ---------------------------------------------------------------------------
# 2. Extractor determinista de entidades
# ---------------------------------------------------------------------------

def test_extractor_montos_igv_modalidad_y_componentes():
    assert parsear_numero_monetario("12,500.50") == Decimal("12500.50")
    assert parsear_numero_monetario("12.500,50") == Decimal("12500.50")
    assert parsear_numero_monetario("S/ 1,000") == Decimal("1000")

    datos = extraer_datos(
        "Se vende mercaderías a clientes por S/ 5,000 añadir IGV, mitad al contado y mitad al crédito; "
        "el costo de ventas fue S/ 3,000."
    )
    assert datos.monto_principal == Decimal("5000")
    assert datos.costo_ventas == Decimal("3000")
    assert datos.modo_igv == ModoIGV.ANADIR
    assert datos.modalidad_pago == ModalidadPago.PARCIAL
    assert datos.porcentaje_efectivo == Decimal("50")
    assert "clientes" in datos.sujetos
    assert "mercaderias" in datos.conceptos

    datos_cred = extraer_datos("Compra de mercaderías por S/ 1,180 IGV incluido a 30 días al crédito.")
    assert datos_cred.monto_principal == Decimal("1180")
    assert datos_cred.modo_igv == ModoIGV.INCLUIDO
    assert datos_cred.modalidad_pago == ModalidadPago.CREDITO_EXPLICITO


# ---------------------------------------------------------------------------
# 3. Generación automática de asientos (16 frases representativas)
# ---------------------------------------------------------------------------

def _asiento_por_linea(resultado, codigo: str):
    return [l for l in resultado.asiento.lineas if l.cuenta_codigo == codigo]


def test_16_frases_contables_generan_asientos_correctos_y_cuadrados():
    saldos = construir_saldos_iniciales(
        [
            {"descripcion": "Efectivo", "cuenta_codigo": "10", "monto": "20000"},
            {"descripcion": "Cuentas por cobrar", "cuenta_codigo": "12", "monto": "5000"},
            {"descripcion": "Mercaderías", "cuenta_codigo": "20", "monto": "8000"},
            {"descripcion": "Cuentas por pagar", "cuenta_codigo": "42", "monto": "4000"},
        ],
        despejar_capital=True,
    )

    # 1. Compra mercaderías + IGV (efectivo por defecto + formato combinado)
    r1 = procesar_enunciado("Se compra mercaderías por S/ 1,000 añadir IGV")[0]
    assert r1.tipo_operacion == TipoOperacion.COMPRA_MERCADERIAS
    assert r1.asiento is not None and r1.asiento.esta_cuadrado
    assert _asiento_por_linea(r1, "20")[0].debe == Decimal("1000.00")
    assert _asiento_por_linea(r1, "40")[0].debe == Decimal("180.00")
    assert _asiento_por_linea(r1, "10")[0].haber == Decimal("1180.00")
    assert any(s.categoria == CategoriaSupuesto.EFECTIVO_DEFAULT for s in r1.supuestos)

    # 2. Compra mercaderías al crédito con IGV incluido
    r2 = procesar_enunciado("Se compra mercaderías al crédito por S/ 2,360 con IGV incluido")[0]
    assert r2.asiento is not None and r2.asiento.esta_cuadrado
    assert _asiento_por_linea(r2, "20")[0].debe == Decimal("2000.00")
    assert _asiento_por_linea(r2, "42")[0].haber == Decimal("2360.00")

    # 3. Compra materias primas pago parcial 40% efectivo / 60% crédito
    r3 = procesar_enunciado(
        "Se adquiere materias primas por S/ 1,000 más IGV, pagando 40% en efectivo y el resto al crédito"
    )[0]
    assert r3.asiento is not None and r3.asiento.esta_cuadrado
    assert _asiento_por_linea(r3, "24")[0].debe == Decimal("1000.00")
    assert _asiento_por_linea(r3, "10")[0].haber == Decimal("472.00")
    assert _asiento_por_linea(r3, "42")[0].haber == Decimal("708.00")

    # 4. Venta con añadir IGV y costo de ventas en monto (todo en un asiento)
    r4 = procesar_enunciado(
        "Se vende mercaderías por S/ 3,000 agregar IGV en efectivo; costo de ventas S/ 1,800"
    )[0]
    assert r4.tipo_operacion == TipoOperacion.VENTA_MERCADERIAS
    assert r4.asiento is not None and r4.asiento.esta_cuadrado
    assert _asiento_por_linea(r4, "10")[0].debe == Decimal("3540.00")
    assert _asiento_por_linea(r4, "70")[0].haber == Decimal("3000.00")
    assert _asiento_por_linea(r4, "40")[0].haber == Decimal("540.00")
    assert _asiento_por_linea(r4, "69")[0].debe == Decimal("1800.00")
    assert _asiento_por_linea(r4, "20")[0].haber == Decimal("1800.00")

    # 5. Venta mitad efectivo / mitad crédito con CV en porcentaje (60%)
    r5 = procesar_enunciado(
        "Venta de mercaderías por S/ 2,000 más IGV, mitad al contado y mitad al crédito; costo de ventas 60%"
    )[0]
    assert r5.asiento is not None and r5.asiento.esta_cuadrado
    assert _asiento_por_linea(r5, "10")[0].debe == Decimal("1180.00")
    assert _asiento_por_linea(r5, "12")[0].debe == Decimal("1180.00")
    assert _asiento_por_linea(r5, "69")[0].debe == Decimal("1200.00")

    # 6. Planilla de sueldos en efectivo
    r6 = procesar_enunciado("Se paga la planilla de sueldos del personal por S/ 4,500 en efectivo")[0]
    assert r6.tipo_operacion == TipoOperacion.PLANILLA_REMUNERACIONES
    assert r6.asiento is not None and r6.asiento.esta_cuadrado
    assert _asiento_por_linea(r6, "62")[0].debe == Decimal("4500.00")
    assert _asiento_por_linea(r6, "10")[0].haber == Decimal("4500.00")

    # 7. Planilla devengada pendiente de pago
    r7 = procesar_enunciado("Se devenga la planilla de remuneraciones por S/ 3,200 quedando pendiente de pago")[0]
    assert r7.asiento is not None and r7.asiento.esta_cuadrado
    assert _asiento_por_linea(r7, "62")[0].debe == Decimal("3200.00")
    assert _asiento_por_linea(r7, "41")[0].haber == Decimal("3200.00")

    # 8. Préstamo bancario recibido
    r8 = procesar_enunciado("Se obtiene un préstamo bancario por S/ 15,000 depositado en cuenta")[0]
    assert r8.tipo_operacion == TipoOperacion.PRESTAMO_RECIBIDO
    assert r8.asiento is not None and r8.asiento.esta_cuadrado
    assert _asiento_por_linea(r8, "10")[0].actividad_flujo == ActividadFlujo.FINANCIAMIENTO
    assert _asiento_por_linea(r8, "45")[0].haber == Decimal("15000.00")

    # 9. Pago de cuota de préstamo (capital + intereses)
    r9 = procesar_enunciado(
        "Se paga cuota del préstamo bancario: capital S/ 1,000 e intereses S/ 200 en efectivo"
    )[0]
    assert r9.tipo_operacion == TipoOperacion.PAGO_PRESTAMO
    assert r9.asiento is not None and r9.asiento.esta_cuadrado
    assert _asiento_por_linea(r9, "45")[0].debe == Decimal("1000.00")
    assert _asiento_por_linea(r9, "67")[0].debe == Decimal("200.00")
    assert _asiento_por_linea(r9, "10")[0].haber == Decimal("1200.00")

    # 10. Cobro parcial de CxC por porcentaje sobre saldo inicial
    r10 = procesar_enunciado(
        "Se cobra el 60% de las cuentas por cobrar comerciales en efectivo",
        saldos_iniciales=saldos,
    )[0]
    assert r10.tipo_operacion == TipoOperacion.COBRO_CXC
    assert r10.asiento is not None and r10.asiento.esta_cuadrado
    assert _asiento_por_linea(r10, "10")[0].debe == Decimal("3000.00")
    assert _asiento_por_linea(r10, "12")[0].haber == Decimal("3000.00")

    # 11. Pago parcial de CxP por porcentaje sobre saldo inicial
    r11 = procesar_enunciado(
        "Se paga el 40% de las cuentas por pagar a proveedores",
        saldos_iniciales=saldos,
    )[0]
    assert r11.tipo_operacion == TipoOperacion.PAGO_CXP
    assert r11.asiento is not None and r11.asiento.esta_cuadrado
    assert _asiento_por_linea(r11, "42")[0].debe == Decimal("1600.00")
    assert _asiento_por_linea(r11, "10")[0].haber == Decimal("1600.00")

    # 12. Depreciación del periodo
    r12 = procesar_enunciado("Se registra la depreciación de maquinaria del periodo por S/ 1,500")[0]
    assert r12.tipo_operacion == TipoOperacion.DEPRECIACION_AMORTIZACION
    assert r12.asiento is not None and r12.asiento.esta_cuadrado
    assert _asiento_por_linea(r12, "68")[0].debe == Decimal("1500.00")
    assert _asiento_por_linea(r12, "39")[0].haber == Decimal("1500.00")

    # 13. Servicio de publicidad con añadir IGV
    r13 = procesar_enunciado("Se contrata servicio de publicidad por S/ 500 más IGV al contado")[0]
    assert r13.tipo_operacion == TipoOperacion.GASTO_SERVICIOS
    assert r13.asiento is not None and r13.asiento.esta_cuadrado
    assert _asiento_por_linea(r13, "63")[0].debe == Decimal("500.00")
    assert _asiento_por_linea(r13, "40")[0].debe == Decimal("90.00")
    assert _asiento_por_linea(r13, "10")[0].haber == Decimal("590.00")

    # 14. Compra de activo fijo al crédito con IGV
    r14 = procesar_enunciado("Se compra una computadora por S/ 4,000 añadir IGV al crédito")[0]
    assert r14.tipo_operacion == TipoOperacion.COMPRA_ACTIVO_FIJO
    assert r14.asiento is not None and r14.asiento.esta_cuadrado
    assert _asiento_por_linea(r14, "33")[0].debe == Decimal("4000.00")
    assert _asiento_por_linea(r14, "40")[0].debe == Decimal("720.00")
    assert _asiento_por_linea(r14, "46")[0].haber == Decimal("4720.00")

    # 15. Otros ingresos llevados a la cuenta 70 con supuesto
    r15 = procesar_enunciado("Se percibe alquileres ganados por S/ 900 en efectivo")[0]
    assert r15.tipo_operacion == TipoOperacion.OTRO_INGRESO_A_70
    assert r15.asiento is not None and r15.asiento.esta_cuadrado
    assert _asiento_por_linea(r15, "70")[0].haber == Decimal("900.00")
    assert any(s.categoria == CategoriaSupuesto.CUENTA_70 for s in r15.supuestos)

    # 16. Pago de arbitrios municipales (efectivo por defecto)
    r16 = procesar_enunciado("Se pagan arbitrios municipales por S/ 350")[0]
    assert r16.tipo_operacion == TipoOperacion.GASTO_TRIBUTOS
    assert r16.asiento is not None and r16.asiento.esta_cuadrado
    assert _asiento_por_linea(r16, "64")[0].debe == Decimal("350.00")
    assert _asiento_por_linea(r16, "10")[0].haber == Decimal("350.00")
    assert any(s.categoria == CategoriaSupuesto.EFECTIVO_DEFAULT for s in r16.supuestos)


# ---------------------------------------------------------------------------
# 4. Integración multi-operación con CasoContable y exclusión
# ---------------------------------------------------------------------------

def test_enunciado_completo_con_exclusion_integra_en_caso_contable():
    enunciado = """
    ① Se compra mercaderías por S/ 2,000 añadir IGV.
    ② Se paga publicidad por S/ 300 más IGV en efectivo.
    ③ Operación de alquiler adelantado por S/ 600 que debe excluirse.
    ④ Se vende mercaderías por S/ 4,000 añadir IGV, costo de ventas S/ 2,200.
    ⑤ Se registra depreciación del periodo por S/ 400.
    """
    resultados = procesar_enunciado(enunciado, excluidas="③")
    caso = CasoContable(
        titulo="Caso Integrado Fase 2",
        operaciones=[r.operacion for r in resultados],
    )
    for res in resultados:
        if not res.operacion.excluida:
            assert res.asiento is not None
            caso.registrar_asiento(res.asiento)
        else:
            assert res.asiento is None

    caso.validar_integridad()
    assert caso.total_operaciones_n == 5
    assert caso.total_excluidas_e == 1
    assert caso.total_asientos_esperados_m == 4
    assert [a.referencia for a in caso.asientos] == ["①", "②", "④", "⑤"]
