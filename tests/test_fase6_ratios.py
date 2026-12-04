"""Pruebas automáticas de la FASE 6: Clasificación y 18 Ratios Financieros."""

from decimal import Decimal

from contabilidad.domain import ActividadFlujo, CasoContable, LineaAsiento, Operacion
from contabilidad.engine import (
    calcular_ratios_financieros,
    construir_saldos_iniciales,
    crear_asiento_compra_mercaderias,
    crear_asiento_manual,
    crear_asiento_venta,
    generar_paquete_estados_financieros,
)


def _paquete_completo_base():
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
    )
    caso = CasoContable(
        titulo="Caso Verificación Manual Ratios",
        operaciones=[
            Operacion(numero_original=1, texto="Compra mercaderías S/ 2,000 + IGV"),
            Operacion(numero_original=2, texto="Venta mercaderías S/ 5,000 + IGV, CV 2,500"),
            Operacion(numero_original=3, texto="Venta mercaderías S/ 4,000 + IGV mitad crédito, CV 2,000"),
            Operacion(numero_original=4, texto="Planilla S/ 1,500"),
            Operacion(numero_original=5, texto="Préstamo recibido S/ 10,000"),
            Operacion(numero_original=6, texto="Pago cuota préstamo: capital 1,000 + intereses 200"),
            Operacion(numero_original=7, texto="Compra equipo S/ 3,000 + IGV"),
            Operacion(numero_original=8, texto="Depreciación S/ 500"),
        ],
        saldos_iniciales=saldos,
    )
    caso.registrar_asiento(crear_asiento_compra_mercaderias(numero_operacion=1, monto="2000", efectivo_explicito=True))
    caso.registrar_asiento(crear_asiento_venta(numero_operacion=2, monto="5000", costo_ventas="2500", efectivo_explicito=True))
    caso.registrar_asiento(crear_asiento_venta(numero_operacion=3, monto="4000", porcentaje_efectivo="50", costo_ventas="2000"))
    caso.registrar_asiento(
        crear_asiento_manual(
            numero_operacion=4,
            glosa="Planilla",
            lineas=[
                LineaAsiento(cuenta_codigo="62", debe="1500", explicacion_monto="Planilla"),
                LineaAsiento(cuenta_codigo="10", haber="1500", explicacion_monto="Efectivo", actividad_flujo=ActividadFlujo.OPERACION),
            ],
        )
    )
    caso.registrar_asiento(
        crear_asiento_manual(
            numero_operacion=5,
            glosa="Préstamo",
            lineas=[
                LineaAsiento(cuenta_codigo="10", debe="10000", explicacion_monto="Desembolso", actividad_flujo=ActividadFlujo.FINANCIAMIENTO),
                LineaAsiento(cuenta_codigo="45", haber="10000", explicacion_monto="Deuda"),
            ],
        )
    )
    caso.registrar_asiento(
        crear_asiento_manual(
            numero_operacion=6,
            glosa="Cuota préstamo",
            lineas=[
                LineaAsiento(cuenta_codigo="45", debe="1000", explicacion_monto="Capital"),
                LineaAsiento(cuenta_codigo="67", debe="200", explicacion_monto="Intereses"),
                LineaAsiento(cuenta_codigo="10", haber="1200", explicacion_monto="Pago", actividad_flujo=ActividadFlujo.FINANCIAMIENTO),
            ],
        )
    )
    caso.registrar_asiento(
        crear_asiento_manual(
            numero_operacion=7,
            glosa="Equipo",
            lineas=[
                LineaAsiento(cuenta_codigo="33", debe="3000", explicacion_monto="Equipo"),
                LineaAsiento(cuenta_codigo="40", debe="540", explicacion_monto="IGV", es_igv=True),
                LineaAsiento(cuenta_codigo="10", haber="3540", explicacion_monto="Pago", actividad_flujo=ActividadFlujo.INVERSION),
            ],
        )
    )
    caso.registrar_asiento(
        crear_asiento_manual(
            numero_operacion=8,
            glosa="Depreciación",
            lineas=[
                LineaAsiento(cuenta_codigo="68", debe="500", explicacion_monto="Depreciación"),
                LineaAsiento(cuenta_codigo="39", haber="500", explicacion_monto="Acumulada"),
            ],
        )
    )
    return generar_paquete_estados_financieros(caso)


def test_18_ratios_verificados_a_mano_sin_19_29_39():
    paquete = _paquete_completo_base()
    reporte = calcular_ratios_financieros(paquete, cok_porcentaje="5")

    cls = reporte.clasificacion
    # Regla 13: 39 (-2500) excluida -> AT Ratios = 58,520 vs AT Balance = 56,020
    assert cls.ac == Decimal("43520.00")
    assert cls.anc == Decimal("15000.00")
    assert cls.at_ratios == Decimal("58520.00")
    assert cls.at_balance_final == Decimal("56020.00")
    assert cls.pc == Decimal("15720.00")
    assert cls.pnc == Decimal("0.00")
    assert cls.pt == Decimal("15720.00")
    assert cls.patrimonio == Decimal("40300.00")

    assert len(reporte.ratios) == 18

    # Liquidez
    assert reporte.obtener("RC").resultado == Decimal("2.77")
    assert reporte.obtener("PA").resultado == Decimal("2.29")
    assert reporte.obtener("REf").resultado == Decimal("1.89")
    assert reporte.obtener("KT").resultado == Decimal("27800.00")

    # Solidez
    assert reporte.obtener("RE").resultado == Decimal("0.27")
    assert reporte.obtener("ESPA").resultado == Decimal("0.39")

    # Solvencia
    assert reporte.obtener("RGFSV").resultado == Decimal("0.02")
    assert reporte.obtener("CGF").resultado == Decimal("12.50")

    # Actividad (365 días, InvProm = (10000+7500)/2 = 8750, CxP = 6000 sin 40 ni 45)
    assert reporte.obtener("RI").resultado == Decimal("0.51")
    assert reporte.obtener("DRI").resultado == Decimal("715.69")
    assert reporte.obtener("RCxC").resultado == Decimal("1.42")
    assert reporte.obtener("DRCxC").resultado == Decimal("257.04")
    assert reporte.obtener("RCxP").resultado == Decimal("0.75")
    assert reporte.obtener("DRCxP").resultado == Decimal("486.67")
    assert reporte.obtener("RTA").resultado == Decimal("0.15")

    # Rentabilidad (COK = 5%)
    mu = reporte.obtener("MU")
    roa = reporte.obtener("ROA")
    rok = reporte.obtener("ROK")
    assert mu.resultado == Decimal("0.26")
    assert mu.resultado_porcentaje == Decimal("25.56")
    assert mu.cumple_optimo is True

    assert roa.resultado == Decimal("0.04")
    assert roa.resultado_porcentaje == Decimal("3.93")
    assert roa.cumple_optimo is False

    assert rok.resultado == Decimal("0.07")
    assert rok.resultado_porcentaje == Decimal("6.57")
    assert rok.cumple_optimo is True


def test_ratios_sin_cok_indica_no_se_puede_comparar():
    paquete = _paquete_completo_base()
    reporte = calcular_ratios_financieros(paquete, cok_porcentaje=None)
    for sigla in ("MU", "ROA", "ROK"):
        r = reporte.obtener(sigla)
        assert r.aplica is True
        assert r.cumple_optimo is None
        assert "COK no dado: no se puede comparar" in r.interpretacion


def test_ratios_datos_faltantes_y_cuentas_fuera_de_grupo():
    saldos = construir_saldos_iniciales(
        [
            {"descripcion": "Efectivo", "cuenta_codigo": "10", "monto": "5000"},
            {"descripcion": "Capital", "cuenta_codigo": "50", "monto": "5000"},
        ]
    )
    caso = CasoContable(
        titulo="Caso sin ventas ni deudas",
        operaciones=[Operacion(numero_original=1, texto="Compra materias primas S/ 1,000 sin IGV")],
        saldos_iniciales=saldos,
    )
    caso.registrar_asiento(
        crear_asiento_compra_mercaderias(
            numero_operacion=1,
            monto="1000",
            aplicar_igv=False,
            cuenta_existencia="24",  # Fuera de los grupos estándar de Regla 13
            efectivo_explicito=True,
        )
    )
    paquete = generar_paquete_estados_financieros(caso)
    reporte = calcular_ratios_financieros(paquete)

    # Cuenta 24 queda fuera del cálculo y se avisa en supuestos
    assert any("24" in c for c in reporte.clasificacion.cuentas_fuera_de_grupo)
    assert any("24" in s.descripcion for s in reporte.supuestos_ratios)

    # Sin ventas, GF, CxC, CxP ni PC -> "No aplica: falta ..."
    for sigla in ("RC", "PA", "REf", "RGFSV", "CGF", "RI", "DRI", "RCxC", "DRCxC", "RCxP", "DRCxP", "RTA", "MU"):
        r = reporte.obtener(sigla)
        assert r.aplica is False
        assert r.resultado_texto.startswith("No aplica: falta ")
