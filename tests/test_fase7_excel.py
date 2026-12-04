"""Pruebas automáticas de la FASE 7: Exportación profesional a Excel (.xlsx)."""

from decimal import Decimal
from pathlib import Path

from openpyxl import load_workbook

from contabilidad.domain import ActividadFlujo, CasoContable, LineaAsiento, Operacion
from contabilidad.engine import (
    calcular_ratios_financieros,
    construir_saldos_iniciales,
    crear_asiento_compra_mercaderias,
    crear_asiento_manual,
    crear_asiento_venta,
    generar_paquete_estados_financieros,
)
from contabilidad.export import (
    HOJAS_EXCEL,
    exportar_excel_archivo,
    exportar_excel_bytes,
)


def _caso_completo_export():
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
        titulo="Caso Integral Excel",
        operaciones=[
            Operacion(numero_original=1, texto="Compra mercaderías S/ 2,000 + IGV"),
            Operacion(numero_original=2, texto="Venta mercaderías S/ 5,000 + IGV, CV 2,500"),
            Operacion(numero_original=3, texto="Operación excluida", excluida=True),
            Operacion(numero_original=4, texto="Compra equipo S/ 3,000 + IGV"),
            Operacion(numero_original=5, texto="Préstamo recibido S/ 5,000"),
        ],
        saldos_iniciales=saldos,
    )
    caso.registrar_asiento(crear_asiento_compra_mercaderias(numero_operacion=1, monto="2000", supuestos=caso.supuestos))
    caso.registrar_asiento(crear_asiento_venta(numero_operacion=2, monto="5000", costo_ventas="2500", supuestos=caso.supuestos))
    caso.registrar_asiento(
        crear_asiento_manual(
            numero_operacion=4,
            glosa="Compra equipo",
            lineas=[
                LineaAsiento(cuenta_codigo="33", debe="3000", explicacion_monto="Equipo"),
                LineaAsiento(cuenta_codigo="40", debe="540", explicacion_monto="IGV", es_igv=True),
                LineaAsiento(cuenta_codigo="10", haber="3540", explicacion_monto="Pago", actividad_flujo=ActividadFlujo.INVERSION),
            ],
        )
    )
    caso.registrar_asiento(
        crear_asiento_manual(
            numero_operacion=5,
            glosa="Préstamo recibido",
            lineas=[
                LineaAsiento(cuenta_codigo="10", debe="5000", explicacion_monto="Desembolso", actividad_flujo=ActividadFlujo.FINANCIAMIENTO),
                LineaAsiento(cuenta_codigo="45", haber="5000", explicacion_monto="Deuda"),
            ],
        )
    )
    paquete = generar_paquete_estados_financieros(caso)
    reporte = calcular_ratios_financieros(paquete, cok_porcentaje="10")
    return paquete, reporte


def _todas_las_celdas_texto(ws) -> list[str]:
    return [
        str(c.value)
        for row in ws.iter_rows()
        for c in row
        if c.value is not None
    ]


def test_exportar_excel_completo_con_8_hojas_formulas_y_formato(tmp_path: Path):
    paquete, reporte = _caso_completo_export()
    ruta_xlsx = tmp_path / "reporte_completo.xlsx"

    exportar_excel_archivo(paquete, reporte, ruta_xlsx)
    assert ruta_xlsx.is_file()
    assert len(exportar_excel_bytes(paquete, reporte)) > 5000

    wb = load_workbook(ruta_xlsx, data_only=False)
    assert wb.sheetnames == HOJAS_EXCEL

    # 1. Supuestos incluye línea de verificación
    textos_sup = " ".join(_todas_las_celdas_texto(wb["Supuestos"]))
    assert "Referencias en el mayor: completas" in textos_sup

    # 2. Fórmulas presentes en Balance inicial, Asientos, Libro mayor, EGP, Balance final y Flujo
    for hoja in ("Balance inicial", "Asientos", "EGP", "Balance final", "Flujo de efectivo"):
        celdas = _todas_las_celdas_texto(wb[hoja])
        assert any(v.startswith("=SUM(") for v in celdas), f"Falta =SUM( en {hoja}"

    celdas_mayor = _todas_las_celdas_texto(wb["Libro mayor"])
    assert any(v.startswith("=ABS(") for v in celdas_mayor)
    assert not any(v.startswith("59 –") for v in celdas_mayor)

    # 3. Flujo incluye Por IGV y Pago de IGV
    textos_flujo = " ".join(_todas_las_celdas_texto(wb["Flujo de efectivo"]))
    assert "Por IGV" in textos_flujo
    assert "Pago de IGV" in textos_flujo

    # 4. Ratios incluye nota de AT y los 18 ratios
    textos_ratios = " ".join(_todas_las_celdas_texto(wb["Ratios"]))
    assert "AT Ratios" in textos_ratios
    assert "Razón Circulante (RC)" in textos_ratios
    assert "Rendimiento sobre el Capital (ROK)" in textos_ratios

    # 5. Formato moneda y anchos legibles
    ws_bf = wb["Balance final"]
    assert any(
        c.number_format and "S/" in c.number_format
        for row in ws_bf.iter_rows()
        for c in row
    )
    assert ws_bf.column_dimensions["B"].width >= 12


def test_exportar_excel_caso_minimalista_sin_inversion_ni_financiamiento(tmp_path: Path):
    caso = CasoContable(
        titulo="Caso Minimalista",
        operaciones=[Operacion(numero_original=1, texto="Aporte de capital S/ 1,000")],
    )
    caso.registrar_asiento(
        crear_asiento_manual(
            numero_operacion=1,
            glosa="Aporte inicial",
            lineas=[
                LineaAsiento(cuenta_codigo="10", debe="1000", explicacion_monto="Caja", actividad_flujo=ActividadFlujo.FINANCIAMIENTO),
                LineaAsiento(cuenta_codigo="50", haber="1000", explicacion_monto="Capital"),
            ],
        )
    )
    paquete = generar_paquete_estados_financieros(caso)
    reporte = calcular_ratios_financieros(paquete)
    ruta_xlsx = tmp_path / "minimalista.xlsx"
    exportar_excel_archivo(paquete, reporte, ruta_xlsx)

    wb = load_workbook(ruta_xlsx, data_only=False)
    assert wb.sheetnames == HOJAS_EXCEL
    textos_flujo = " ".join(_todas_las_celdas_texto(wb["Flujo de efectivo"]))
    assert "Sin movimiento" in textos_flujo
