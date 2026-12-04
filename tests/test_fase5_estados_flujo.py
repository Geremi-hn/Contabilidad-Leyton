"""Pruebas automáticas de la FASE 5: Libro Mayor, Estados Financieros y Flujo de Efectivo."""

from decimal import Decimal

from contabilidad.domain import (
    ActividadFlujo,
    CasoContable,
    LineaAsiento,
    Operacion,
    Supuesto,
)
from contabilidad.engine import (
    construir_saldos_iniciales,
    crear_asiento_compra_mercaderias,
    crear_asiento_manual,
    crear_asiento_venta,
    generar_paquete_estados_financieros,
)
from contabilidad.ui import SesionCaso


def test_caso_completo_cuadra_en_mayor_balances_egp_y_flujo_efectivo():
    supuestos: list[Supuesto] = []
    saldos = construir_saldos_iniciales(
        [
            {"descripcion": "Efectivo", "cuenta_codigo": "10", "monto": "20000"},
            {"descripcion": "Cuentas por cobrar", "cuenta_codigo": "12", "monto": "4000"},
            {"descripcion": "Mercaderías", "cuenta_codigo": "20", "monto": "10000"},
            {"descripcion": "Propiedad, planta y equipo", "cuenta_codigo": "33", "monto": "12000"},
            {"descripcion": "Depreciación acumulada", "cuenta_codigo": "39", "monto": "2000"},
            {"descripcion": "Cuentas por pagar", "cuenta_codigo": "42", "monto": "6000"},
            {"descripcion": "Resultados acumulados", "cuenta_codigo": "59", "monto": "3000"},
        ],
        despejar_capital=True,
        supuestos=supuestos,
    )

    operaciones = [
        Operacion(numero_original=1, texto="Compra de mercaderías por S/ 2,000 añadir IGV"),
        Operacion(numero_original=2, texto="Venta de mercaderías por S/ 5,000 añadir IGV al contado, CV S/ 2,500"),
        Operacion(numero_original=3, texto="Venta de mercaderías por S/ 4,000 añadir IGV, mitad efectivo, CV S/ 2,000"),
        Operacion(numero_original=4, texto="Pago de planilla por S/ 1,500 en efectivo"),
        Operacion(numero_original=5, texto="Operación promocional excluida", excluida=True),
        Operacion(numero_original=6, texto="Préstamo bancario recibido por S/ 10,000"),
        Operacion(numero_original=7, texto="Pago de cuota préstamo: capital 1,000 + intereses 200"),
        Operacion(numero_original=8, texto="Compra de equipo de cómputo por S/ 3,000 añadir IGV"),
        Operacion(numero_original=9, texto="Depreciación del ejercicio por S/ 500"),
    ]
    caso = CasoContable(
        titulo="Caso Integral Fase 5",
        operaciones=operaciones,
        saldos_iniciales=saldos,
        supuestos=supuestos,
    )

    caso.registrar_asiento(crear_asiento_compra_mercaderias(numero_operacion=1, monto="2000", supuestos=caso.supuestos))
    caso.registrar_asiento(crear_asiento_venta(numero_operacion=2, monto="5000", costo_ventas="2500", efectivo_explicito=True, supuestos=caso.supuestos))
    caso.registrar_asiento(crear_asiento_venta(numero_operacion=3, monto="4000", porcentaje_efectivo="50", costo_ventas="2000", supuestos=caso.supuestos))
    caso.registrar_asiento(
        crear_asiento_manual(
            numero_operacion=4,
            glosa="Pago de planilla",
            lineas=[
                LineaAsiento(cuenta_codigo="62", debe="1500", explicacion_monto="Planilla"),
                LineaAsiento(cuenta_codigo="10", haber="1500", explicacion_monto="Pago efectivo", actividad_flujo=ActividadFlujo.OPERACION),
            ],
        )
    )
    caso.registrar_asiento(
        crear_asiento_manual(
            numero_operacion=6,
            glosa="Préstamo bancario recibido",
            lineas=[
                LineaAsiento(cuenta_codigo="10", debe="10000", explicacion_monto="Desembolso", actividad_flujo=ActividadFlujo.FINANCIAMIENTO),
                LineaAsiento(cuenta_codigo="45", haber="10000", explicacion_monto="Deuda bancaria"),
            ],
        )
    )
    caso.registrar_asiento(
        crear_asiento_manual(
            numero_operacion=7,
            glosa="Pago de cuota del préstamo",
            lineas=[
                LineaAsiento(cuenta_codigo="45", debe="1000", explicacion_monto="Capital amortizado"),
                LineaAsiento(cuenta_codigo="67", debe="200", explicacion_monto="Intereses"),
                LineaAsiento(cuenta_codigo="10", haber="1200", explicacion_monto="Salida banco", actividad_flujo=ActividadFlujo.FINANCIAMIENTO),
            ],
        )
    )
    caso.registrar_asiento(
        crear_asiento_manual(
            numero_operacion=8,
            glosa="Compra de equipo de cómputo",
            lineas=[
                LineaAsiento(cuenta_codigo="33", debe="3000", explicacion_monto="Valor equipo"),
                LineaAsiento(cuenta_codigo="40", debe="540", explicacion_monto="IGV 18%", es_igv=True),
                LineaAsiento(cuenta_codigo="10", haber="3540", explicacion_monto="Pago total", actividad_flujo=ActividadFlujo.INVERSION),
            ],
        )
    )
    caso.registrar_asiento(
        crear_asiento_manual(
            numero_operacion=9,
            glosa="Depreciación del periodo",
            lineas=[
                LineaAsiento(cuenta_codigo="68", debe="500", explicacion_monto="Gasto depreciación"),
                LineaAsiento(cuenta_codigo="39", haber="500", explicacion_monto="Depreciación acumulada"),
            ],
        )
    )

    paquete = generar_paquete_estados_financieros(caso)

    # 1. Libro Mayor: sin 59, referencias exactas sin ⑤, 60/61 saldadas
    mayor = paquete.libro_mayor
    assert mayor.referencias_completas is True
    assert mayor.obtener_cuenta("59") is None
    assert mayor.referencias_encontradas == ["①", "②", "③", "④", "⑥", "⑦", "⑧", "⑨"]
    assert mayor.obtener_cuenta("60").saldo_final == Decimal("0.00")
    assert mayor.obtener_cuenta("61").saldo_final == Decimal("0.00")
    assert mayor.saldo_neto_deudor("10") == Decimal("29660.00")

    # 2. Balance Inicial
    bi = paquete.balance_inicial
    assert bi.esta_cuadrado is True
    assert bi.total_activo == Decimal("44000.00")
    assert bi.total_pasivo == Decimal("6000.00")
    assert bi.total_patrimonio == Decimal("38000.00")

    # 3. EGP (70 y elemento 6 conservan saldo sin asientos de cierre)
    egp = paquete.egp
    assert egp.total_ingresos == Decimal("9000.00")
    assert egp.costo_ventas == Decimal("4500.00")
    assert egp.utilidad_bruta == Decimal("4500.00")
    assert egp.gastos_financieros == Decimal("200.00")
    assert egp.total_gastos == Decimal("6700.00")
    assert egp.utilidad_del_ejercicio == Decimal("2300.00")

    # 4. Balance Final: 59 = SI(3000) + Utilidad(2300) = 5300, A = P + Pt
    bf = paquete.balance_final
    assert bf.esta_cuadrado is True
    assert bf.total_activo == Decimal("56020.00")
    assert bf.total_pasivo == Decimal("15720.00")
    assert bf.total_patrimonio == Decimal("40300.00")
    cta_59_bf = next(l for l in bf.patrimonio if l.cuenta_codigo == "59")
    assert cta_59_bf.monto == Decimal("5300.00")

    # 5. Flujo de Efectivo: solo desde cuenta 10, IGV separado, capital/interés separados
    flujo = paquete.flujo_efectivo
    assert flujo.cuadra_con_cuenta_10 is True
    assert flujo.saldo_inicial == Decimal("20000.00")
    assert flujo.operacion.saldo == Decimal("3860.00")
    assert flujo.inversion.saldo == Decimal("-3000.00")
    assert flujo.financiamiento.saldo == Decimal("8800.00")
    assert flujo.saldo_final == Decimal("29660.00")
    assert flujo.saldo_final == flujo.saldo_cuenta_10

    por_igv = next(l for l in flujo.operacion.entradas if l.descripcion == "Por IGV")
    pago_igv = next(l for l in flujo.operacion.salidas if l.descripcion == "Pago de IGV")
    assert por_igv.monto == Decimal("1260.00")
    assert pago_igv.monto == Decimal("-900.00")
    assert len(flujo.financiamiento.salidas) == 2

    # 6. Línea de verificación final obligatoria
    assert paquete.linea_verificacion == (
        "Operaciones del enunciado: 9 (excluidas: ⑤) | "
        "Asientos: 8 | Referencias en el mayor: completas | "
        "Flujo de efectivo: saldo final = saldo cuenta 10"
    )


def test_caso_con_perdida_y_cuenta_40_deudora_cuadra_balance_y_flujo():
    saldos = construir_saldos_iniciales(
        [
            {"descripcion": "Efectivo", "cuenta_codigo": "10", "monto": "10000"},
            {"descripcion": "Capital", "cuenta_codigo": "50", "monto": "10000"},
        ]
    )
    caso = CasoContable(
        titulo="Caso con pérdida e IGV a favor",
        operaciones=[
            Operacion(numero_original=1, texto="Compra mercaderías S/ 2,000 + IGV"),
            Operacion(numero_original=2, texto="Pago de alquiler oficina S/ 1,000 + IGV"),
        ],
        saldos_iniciales=saldos,
    )
    caso.registrar_asiento(crear_asiento_compra_mercaderias(numero_operacion=1, monto="2000", efectivo_explicito=True))
    caso.registrar_asiento(
        crear_asiento_manual(
            numero_operacion=2,
            glosa="Alquiler oficina",
            lineas=[
                LineaAsiento(cuenta_codigo="63", debe="1000", explicacion_monto="Alquiler"),
                LineaAsiento(cuenta_codigo="40", debe="180", explicacion_monto="IGV 18%", es_igv=True),
                LineaAsiento(cuenta_codigo="10", haber="1180", explicacion_monto="Pago efectivo", actividad_flujo=ActividadFlujo.OPERACION),
            ],
        )
    )

    paquete = generar_paquete_estados_financieros(caso)
    assert paquete.egp.utilidad_del_ejercicio == Decimal("-1000.00")
    cta_40 = next(l for l in paquete.balance_final.activos if l.cuenta_codigo == "40")
    assert cta_40.monto == Decimal("540.00")
    cta_59 = next(l for l in paquete.balance_final.patrimonio if l.cuenta_codigo == "59")
    assert cta_59.monto == Decimal("-1000.00")
    assert paquete.balance_final.esta_cuadrado is True
    assert paquete.flujo_efectivo.saldo_final == Decimal("6460.00")
    assert paquete.flujo_efectivo.cuadra_con_cuenta_10 is True


def test_sesion_caso_genera_paquete_completo_tras_confirmar_operaciones():
    sesion = SesionCaso.cargar_desde_enunciado(
        titulo="Caso Sesion -> Estados",
        enunciado=(
            "① Se compra mercaderías por S/ 1,000 añadir IGV.\n"
            "② Se vende mercaderías por S/ 2,000 añadir IGV, costo de ventas S/ 1,000."
        ),
        items_saldos_iniciales=[
            {"descripcion": "Efectivo", "cuenta_codigo": "10", "monto": "5000"},
            {"descripcion": "Mercaderías", "cuenta_codigo": "20", "monto": "1000"},
        ],
        despejar_capital=True,
    )
    for idx in range(len(sesion.items)):
        it = sesion.items[idx]
        sesion.confirmar_operacion(idx, it.filas_editables, it.glosa_editable)

    caso, _ = sesion.construir_caso_contable()
    paquete = generar_paquete_estados_financieros(caso)
    assert paquete.egp.utilidad_del_ejercicio == Decimal("1000.00")
    assert paquete.balance_final.esta_cuadrado is True
    assert paquete.flujo_efectivo.cuadra_con_cuenta_10 is True
