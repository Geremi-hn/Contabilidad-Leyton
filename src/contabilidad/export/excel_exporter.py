"""Exportador profesional a Excel (.xlsx) con 8 hojas ordenadas, estilos y fórmulas."""

from __future__ import annotations

from decimal import Decimal
from io import BytesIO
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from contabilidad.domain.moneda import TipoCambio
from contabilidad.engine.assumptions import PaqueteEstadosFinancieros
from contabilidad.engine.cashflow import SeccionFlujo
from contabilidad.engine.ratios import ReporteRatios
from contabilidad.engine.statements import BalanceGeneral, LineaEstadoFinanciero
from contabilidad.export.equivalentes import nota_tipo_cambio, secciones_equivalentes

HOJAS_EXCEL = [
    "Supuestos",
    "Balance inicial",
    "Asientos",
    "Libro mayor",
    "EGP",
    "Balance final",
    "Flujo de efectivo",
    "Ratios",
]

FORMATO_MONEDA = '"S/ "#,##0.00;-"S/ "#,##0.00;"S/ "0.00'

_FILL_TITULO = PatternFill(start_color="1B365D", end_color="1B365D", fill_type="solid")
_FILL_SECCION = PatternFill(start_color="D9E1F2", end_color="D9E1F2", fill_type="solid")
_FILL_CABECERA = PatternFill(start_color="2F5597", end_color="2F5597", fill_type="solid")
_FILL_TOTAL = PatternFill(start_color="E9EDF4", end_color="E9EDF4", fill_type="solid")
_FILL_OK = PatternFill(start_color="E2EFDA", end_color="E2EFDA", fill_type="solid")

_FONT_TITULO = Font(name="Calibri", size=13, bold=True, color="FFFFFF")
_FONT_SECCION = Font(name="Calibri", size=11, bold=True, color="1B365D")
_FONT_CABECERA = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
_FONT_NORMAL = Font(name="Calibri", size=10, color="000000")
_FONT_NEGRITA = Font(name="Calibri", size=10, bold=True, color="000000")

_BORDE_FINO = Side(border_style="thin", color="BFBFBF")
_BORDE_DOBLE = Side(border_style="double", color="1B365D")
_BORDE_CELDA = Border(left=_BORDE_FINO, right=_BORDE_FINO, top=_BORDE_FINO, bottom=_BORDE_FINO)
_BORDE_TOTAL = Border(
    left=_BORDE_FINO, right=_BORDE_FINO, top=_BORDE_FINO, bottom=_BORDE_DOBLE
)


def _aplicar_titulo(ws: Worksheet, fila: int, texto: str, col_fin: int) -> int:
    ws.merge_cells(start_row=fila, start_column=1, end_row=fila, end_column=col_fin)
    celda = ws.cell(row=fila, column=1, value=texto)
    celda.font = _FONT_TITULO
    celda.fill = _FILL_TITULO
    celda.alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[fila].height = 24
    return fila + 1


def _aplicar_subtitulo(ws: Worksheet, fila: int, texto: str, col_fin: int) -> int:
    ws.merge_cells(start_row=fila, start_column=1, end_row=fila, end_column=col_fin)
    celda = ws.cell(row=fila, column=1, value=texto)
    celda.font = _FONT_SECCION
    celda.fill = _FILL_SECCION
    celda.alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[fila].height = 20
    return fila + 1


def _escribir_cabecera(ws: Worksheet, fila: int, headers: list[str], col_inicio: int = 1) -> int:
    for idx, titulo in enumerate(headers, start=col_inicio):
        c = ws.cell(row=fila, column=idx, value=titulo)
        c.font = _FONT_CABECERA
        c.fill = _FILL_CABECERA
        c.border = _BORDE_CELDA
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[fila].height = 20
    return fila + 1


def _estilar_celda(
    ws: Worksheet,
    fila: int,
    col: int,
    valor: object,
    *,
    moneda: bool = False,
    negrita: bool = False,
    es_total: bool = False,
    centrado: bool = False,
) -> None:
    celda = ws.cell(row=fila, column=col, value=valor)
    celda.font = _FONT_NEGRITA if (negrita or es_total) else _FONT_NORMAL
    celda.border = _BORDE_TOTAL if es_total else _BORDE_CELDA
    if es_total:
        celda.fill = _FILL_TOTAL
    if moneda:
        celda.number_format = FORMATO_MONEDA
        celda.alignment = Alignment(horizontal="right", vertical="center")
    elif centrado:
        celda.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    else:
        celda.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)


def _autoajustar_columnas(ws: Worksheet, ancho_min: int = 12, ancho_max: int = 52) -> None:
    for col in ws.columns:
        col_letter = get_column_letter(col[0].column)
        max_len = 0
        for celda in col:
            val = "" if celda.value is None else str(celda.value)
            if val.startswith("="):
                val = "S/ 999,999.99"
            lineas = val.splitlines() or [""]
            max_len = max(max_len, *(len(l) for l in lineas))
        ws.column_dimensions[col_letter].width = max(ancho_min, min(max_len + 4, ancho_max))


def _llenar_hoja_supuestos(
    ws: Worksheet,
    paquete: PaqueteEstadosFinancieros,
    reporte_ratios: ReporteRatios,
) -> None:
    fila = _aplicar_titulo(ws, 1, f"SUPUESTOS Y ACLARACIONES – {paquete.titulo}", 5)
    c_ver = ws.cell(row=fila, column=1, value=paquete.linea_verificacion)
    ws.merge_cells(start_row=fila, start_column=1, end_row=fila, end_column=5)
    c_ver.font = _FONT_NEGRITA
    c_ver.fill = _FILL_OK
    c_ver.border = _BORDE_CELDA
    fila += 2

    if paquete.saldos_iniciales:
        fila = _aplicar_subtitulo(ws, fila, "Puntos del Balance Inicial (sin asiento de apertura)", 5)
        fila = _escribir_cabecera(ws, fila, ["Letra", "Cód.", "Descripción", "Lado", "Monto (S/)"])
        for s in paquete.saldos_iniciales:
            _estilar_celda(ws, fila, 1, s.letra, centrado=True)
            _estilar_celda(ws, fila, 2, s.cuenta_codigo, centrado=True)
            _estilar_celda(ws, fila, 3, f"{s.descripcion} ({s.explicacion})")
            _estilar_celda(ws, fila, 4, s.lado.value, centrado=True)
            _estilar_celda(ws, fila, 5, float(s.monto), moneda=True)
            fila += 1
        fila += 1

    fila = _aplicar_subtitulo(ws, fila, "Supuestos y aclaraciones del caso y ratios", 5)
    fila = _escribir_cabecera(ws, fila, ["#", "Categoría", "Ref.", "Origen", "Descripción"])
    vistos: set[tuple[str, str | None, str]] = set()
    todos = list(paquete.supuestos) + list(reporte_ratios.supuestos_ratios)
    indice = 1
    for sup in todos:
        clave = (sup.categoria.value, sup.referencia, sup.descripcion)
        if clave in vistos:
            continue
        vistos.add(clave)
        _estilar_celda(ws, fila, 1, indice, centrado=True)
        _estilar_celda(ws, fila, 2, sup.categoria.value)
        _estilar_celda(ws, fila, 3, sup.referencia or "—", centrado=True)
        _estilar_celda(ws, fila, 4, "Automático" if sup.automatico else "Manual", centrado=True)
        ws.merge_cells(start_row=fila, start_column=5, end_row=fila, end_column=5)
        _estilar_celda(ws, fila, 5, sup.descripcion)
        fila += 1
        indice += 1

    _autoajustar_columnas(ws)


def _escribir_bloque_balance(
    ws: Worksheet,
    fila: int,
    titulo_bloque: str,
    lineas: list[LineaEstadoFinanciero],
    etiqueta_total: str,
) -> tuple[int, int]:
    """Escribe un bloque (Activo, Pasivo o Patrimonio) y retorna (siguiente_fila, fila_total)."""
    fila = _aplicar_subtitulo(ws, fila, titulo_bloque, 4)
    fila = _escribir_cabecera(ws, fila, ["Cód.", "Cuenta", "Monto (S/)", "Nota"])
    inicio_datos = fila
    for l in lineas:
        _estilar_celda(ws, fila, 1, l.cuenta_codigo, centrado=True)
        _estilar_celda(ws, fila, 2, l.cuenta_nombre)
        _estilar_celda(ws, fila, 3, float(l.monto), moneda=True)
        _estilar_celda(ws, fila, 4, l.nota)
        fila += 1
    fin_datos = fila - 1
    formula = f"=SUM(C{inicio_datos}:C{fin_datos})" if fin_datos >= inicio_datos else 0.0
    _estilar_celda(ws, fila, 1, "", es_total=True)
    _estilar_celda(ws, fila, 2, etiqueta_total, es_total=True)
    _estilar_celda(ws, fila, 3, formula, moneda=True, es_total=True)
    _estilar_celda(ws, fila, 4, "", es_total=True)
    return fila + 2, fila


def _llenar_hoja_balance(ws: Worksheet, titulo: str, balance: BalanceGeneral) -> None:
    fila = _aplicar_titulo(ws, 1, titulo, 4) + 1
    fila, fila_act = _escribir_bloque_balance(ws, fila, "ACTIVO", balance.activos, "Total Activo")
    fila, fila_pas = _escribir_bloque_balance(ws, fila, "PASIVO", balance.pasivos, "Total Pasivo")
    fila, fila_pat = _escribir_bloque_balance(ws, fila, "PATRIMONIO", balance.patrimonio, "Total Patrimonio")

    _estilar_celda(ws, fila, 1, "", es_total=True)
    _estilar_celda(ws, fila, 2, "Total Pasivo + Patrimonio", es_total=True)
    _estilar_celda(ws, fila, 3, f"=C{fila_pas}+C{fila_pat}", moneda=True, es_total=True)
    _estilar_celda(ws, fila, 4, "A = P + Pt", es_total=True)
    fila += 1

    _estilar_celda(ws, fila, 1, "", negrita=True)
    _estilar_celda(ws, fila, 2, "Diferencia de cuadre (Activo − Pasivo − Patrimonio)", negrita=True)
    _estilar_celda(ws, fila, 3, f"=C{fila_act}-C{fila - 1}", moneda=True, negrita=True)
    _estilar_celda(ws, fila, 4, "Debe ser 0.00")

    _autoajustar_columnas(ws)


def _llenar_hoja_asientos(ws: Worksheet, paquete: PaqueteEstadosFinancieros) -> None:
    fila = _aplicar_titulo(ws, 1, f"LIBRO DIARIO / ASIENTOS ({len(paquete.asientos)}) – {paquete.titulo}", 5) + 1
    for asiento in paquete.asientos:
        fila = _aplicar_subtitulo(ws, fila, f"Operación {asiento.referencia} – {asiento.glosa}", 5)
        fila = _escribir_cabecera(ws, fila, ["Cód.", "Cuenta", "Debe (S/)", "Haber (S/)", "Explicación del monto"])
        inicio = fila
        for l in asiento.lineas:
            _estilar_celda(ws, fila, 1, l.cuenta_codigo, centrado=True)
            _estilar_celda(ws, fila, 2, l.cuenta_nombre)
            _estilar_celda(ws, fila, 3, float(l.debe) if l.debe > 0 else 0.0, moneda=True)
            _estilar_celda(ws, fila, 4, float(l.haber) if l.haber > 0 else 0.0, moneda=True)
            _estilar_celda(ws, fila, 5, l.explicacion_monto)
            fila += 1
        fin = fila - 1
        _estilar_celda(ws, fila, 1, "", es_total=True)
        _estilar_celda(ws, fila, 2, f"Sumas iguales ({asiento.referencia})", es_total=True)
        _estilar_celda(ws, fila, 3, f"=SUM(C{inicio}:C{fin})", moneda=True, es_total=True)
        _estilar_celda(ws, fila, 4, f"=SUM(D{inicio}:D{fin})", moneda=True, es_total=True)
        _estilar_celda(ws, fila, 5, "Cuadrado", es_total=True)
        fila += 2

    _autoajustar_columnas(ws)


def _llenar_hoja_mayor(ws: Worksheet, paquete: PaqueteEstadosFinancieros) -> None:
    fila = _aplicar_titulo(ws, 1, f"LIBRO MAYOR (CUENTAS T) – {paquete.titulo}", 9) + 1
    cuentas = paquete.libro_mayor.cuentas_t

    for i in range(0, len(cuentas), 2):
        par = cuentas[i : i + 2]
        max_movs = max(max(len(c.debe), len(c.haber), 1) for c in par)

        for idx_c, cuenta in enumerate(par):
            col0 = 1 if idx_c == 0 else 6
            ws.merge_cells(start_row=fila, start_column=col0, end_row=fila, end_column=col0 + 3)
            hdr = ws.cell(row=fila, column=col0, value=f"{cuenta.cuenta_codigo} – {cuenta.cuenta_nombre}")
            hdr.font = _FONT_SECCION
            hdr.fill = _FILL_SECCION
            hdr.border = _BORDE_CELDA
            _escribir_cabecera(ws, fila + 1, ["Ref.", "Debe (S/)", "Ref.", "Haber (S/)"], col_inicio=col0)

            inicio_mov = fila + 2
            for j in range(max_movs):
                r = inicio_mov + j
                if j < len(cuenta.debe):
                    _estilar_celda(ws, r, col0, cuenta.debe[j].referencia, centrado=True)
                    _estilar_celda(ws, r, col0 + 1, float(cuenta.debe[j].monto), moneda=True)
                else:
                    _estilar_celda(ws, r, col0, "")
                    _estilar_celda(ws, r, col0 + 1, "")
                if j < len(cuenta.haber):
                    _estilar_celda(ws, r, col0 + 2, cuenta.haber[j].referencia, centrado=True)
                    _estilar_celda(ws, r, col0 + 3, float(cuenta.haber[j].monto), moneda=True)
                else:
                    _estilar_celda(ws, r, col0 + 2, "")
                    _estilar_celda(ws, r, col0 + 3, "")

            fin_mov = inicio_mov + max_movs - 1
            r_tot = fin_mov + 1
            col_d = get_column_letter(col0 + 1)
            col_h = get_column_letter(col0 + 3)
            _estilar_celda(ws, r_tot, col0, "Total D", es_total=True)
            _estilar_celda(ws, r_tot, col0 + 1, f"=SUM({col_d}{inicio_mov}:{col_d}{fin_mov})", moneda=True, es_total=True)
            _estilar_celda(ws, r_tot, col0 + 2, "Total H", es_total=True)
            _estilar_celda(ws, r_tot, col0 + 3, f"=SUM({col_h}{inicio_mov}:{col_h}{fin_mov})", moneda=True, es_total=True)

            r_sal = r_tot + 1
            _estilar_celda(ws, r_sal, col0, "Saldo", negrita=True)
            _estilar_celda(ws, r_sal, col0 + 1, f"=ABS({col_d}{r_tot}-{col_h}{r_tot})", moneda=True, negrita=True)
            _estilar_celda(ws, r_sal, col0 + 2, cuenta.lado_saldo, centrado=True, negrita=True)
            _estilar_celda(ws, r_sal, col0 + 3, "")

        fila += max_movs + 5

    _autoajustar_columnas(ws, ancho_min=10, ancho_max=28)
    ws.column_dimensions["E"].width = 4


def _llenar_hoja_egp(ws: Worksheet, paquete: PaqueteEstadosFinancieros) -> None:
    egp = paquete.egp
    fila = _aplicar_titulo(ws, 1, f"ESTADO DE GANANCIAS Y PÉRDIDAS – {paquete.titulo}", 3) + 1

    fila = _aplicar_subtitulo(ws, fila, "INGRESOS (Sin asientos de cierre)", 3)
    fila = _escribir_cabecera(ws, fila, ["Cód.", "Cuenta", "Monto (S/)"])
    ini_ing = fila
    for l in egp.ingresos:
        _estilar_celda(ws, fila, 1, l.cuenta_codigo, centrado=True)
        _estilar_celda(ws, fila, 2, l.cuenta_nombre)
        _estilar_celda(ws, fila, 3, float(l.monto), moneda=True)
        fila += 1
    fin_ing = fila - 1
    _estilar_celda(ws, fila, 1, "", es_total=True)
    _estilar_celda(ws, fila, 2, "Total Ingresos", es_total=True)
    _estilar_celda(ws, fila, 3, f"=SUM(C{ini_ing}:C{fin_ing})" if fin_ing >= ini_ing else 0.0, moneda=True, es_total=True)
    fila_tot_ing = fila
    fila += 2

    fila = _aplicar_subtitulo(ws, fila, "GASTOS (Incluye Costo de Ventas 69)", 3)
    fila = _escribir_cabecera(ws, fila, ["Cód.", "Cuenta", "Monto (S/)"])
    ini_gas = fila
    for l in egp.gastos:
        _estilar_celda(ws, fila, 1, l.cuenta_codigo, centrado=True)
        _estilar_celda(ws, fila, 2, l.cuenta_nombre)
        _estilar_celda(ws, fila, 3, float(l.monto), moneda=True)
        fila += 1
    fin_gas = fila - 1
    _estilar_celda(ws, fila, 1, "", es_total=True)
    _estilar_celda(ws, fila, 2, "Total Gastos", es_total=True)
    _estilar_celda(ws, fila, 3, f"=SUM(C{ini_gas}:C{fin_gas})" if fin_gas >= ini_gas else 0.0, moneda=True, es_total=True)
    fila_tot_gas = fila
    fila += 2

    _estilar_celda(ws, fila, 1, "EGP", es_total=True, centrado=True)
    _estilar_celda(ws, fila, 2, "RESULTADO DEL EJERCICIO (Utilidad / Pérdida)", es_total=True)
    _estilar_celda(ws, fila, 3, f"=C{fila_tot_ing}-C{fila_tot_gas}", moneda=True, es_total=True)

    _autoajustar_columnas(ws)


def _escribir_seccion_flujo(ws: Worksheet, fila: int, seccion: SeccionFlujo) -> tuple[int, int]:
    fila = _aplicar_subtitulo(ws, fila, seccion.nombre, 4)
    fila = _escribir_cabecera(ws, fila, ["Tipo", "Ref.", "Descripción", "Importe (S/)"])
    if seccion.sin_movimiento:
        _estilar_celda(ws, fila, 1, "—", centrado=True)
        _estilar_celda(ws, fila, 2, "—", centrado=True)
        _estilar_celda(ws, fila, 3, "Sin movimiento")
        _estilar_celda(ws, fila, 4, 0.0, moneda=True)
        fila_sal = fila
        return fila + 2, fila_sal

    ini = fila
    for l in seccion.entradas:
        _estilar_celda(ws, fila, 1, "Entrada", centrado=True)
        _estilar_celda(ws, fila, 2, l.referencia, centrado=True)
        _estilar_celda(ws, fila, 3, l.descripcion)
        _estilar_celda(ws, fila, 4, float(l.monto), moneda=True)
        fila += 1
    for l in seccion.salidas:
        _estilar_celda(ws, fila, 1, "Salida", centrado=True)
        _estilar_celda(ws, fila, 2, l.referencia, centrado=True)
        _estilar_celda(ws, fila, 3, l.descripcion)
        _estilar_celda(ws, fila, 4, float(l.monto), moneda=True)
        fila += 1
    fin = fila - 1
    _estilar_celda(ws, fila, 1, "", es_total=True)
    _estilar_celda(ws, fila, 2, "", es_total=True)
    _estilar_celda(ws, fila, 3, f"Saldo {seccion.nombre}", es_total=True)
    _estilar_celda(ws, fila, 4, f"=SUM(D{ini}:D{fin})", moneda=True, es_total=True)
    return fila + 2, fila


def _llenar_hoja_flujo(ws: Worksheet, paquete: PaqueteEstadosFinancieros) -> None:
    flujo = paquete.flujo_efectivo
    fila = _aplicar_titulo(ws, 1, f"ESTADO DE FLUJO DE EFECTIVO (Cuenta 10) – {paquete.titulo}", 4) + 1

    _estilar_celda(ws, fila, 1, "SI", centrado=True, negrita=True)
    _estilar_celda(ws, fila, 2, "10", centrado=True, negrita=True)
    _estilar_celda(ws, fila, 3, "SALDO INICIAL DE CAJA", negrita=True)
    _estilar_celda(ws, fila, 4, float(flujo.saldo_inicial), moneda=True, negrita=True)
    fila_si = fila
    fila += 2

    fila, fila_a = _escribir_seccion_flujo(ws, fila, flujo.operacion)
    fila, fila_b = _escribir_seccion_flujo(ws, fila, flujo.inversion)
    fila, fila_c = _escribir_seccion_flujo(ws, fila, flujo.financiamiento)

    _estilar_celda(ws, fila, 1, "FINAL", es_total=True, centrado=True)
    _estilar_celda(ws, fila, 2, "10", es_total=True, centrado=True)
    _estilar_celda(ws, fila, 3, "SALDO DE CAJA FINAL (SI + A + B + C)", es_total=True)
    _estilar_celda(ws, fila, 4, f"=D{fila_si}+D{fila_a}+D{fila_b}+D{fila_c}", moneda=True, es_total=True)
    fila_final = fila
    fila += 1

    _estilar_celda(ws, fila, 1, "Mayor", centrado=True)
    _estilar_celda(ws, fila, 2, "10", centrado=True)
    _estilar_celda(ws, fila, 3, "Saldo final Cuenta T (10) Efectivo")
    _estilar_celda(ws, fila, 4, float(flujo.saldo_cuenta_10), moneda=True)
    fila += 1

    _estilar_celda(ws, fila, 1, "Check", centrado=True, negrita=True)
    _estilar_celda(ws, fila, 2, "", negrita=True)
    _estilar_celda(ws, fila, 3, "Diferencia (Flujo − Cuenta 10)", negrita=True)
    _estilar_celda(ws, fila, 4, f"=D{fila_final}-D{fila - 1}", moneda=True, negrita=True)

    _autoajustar_columnas(ws)


def _llenar_hoja_ratios(ws: Worksheet, titulo: str, reporte: ReporteRatios) -> None:
    cls = reporte.clasificacion
    fila = _aplicar_titulo(ws, 1, f"RATIOS FINANCIEROS – {titulo}", 7) + 1

    fila = _aplicar_subtitulo(ws, fila, "Tabla de clasificación de cuentas (Regla 13 – sin 19, 29 ni 39)", 7)
    fila = _escribir_cabecera(ws, fila, ["Grupo", "Cuentas y saldos", "Total (S/)"])
    filas_por_nombre: dict[str, int] = {}
    for item in cls.filas:
        _estilar_celda(ws, fila, 1, item.grupo, negrita=("Total" in item.grupo))
        _estilar_celda(ws, fila, 2, " | ".join(item.cuentas_detalle) if item.cuentas_detalle else "—")
        if item.grupo == "Activo Total Ratios (AT)":
            valor = f"=C{filas_por_nombre['Activo Circulante (AC)']}+C{filas_por_nombre['Activo No Circulante (ANC)']}"
        elif item.grupo == "Pasivo Total (PT)":
            valor = f"=C{filas_por_nombre['Pasivo Circulante (PC)']}+C{filas_por_nombre['Pasivo No Circulante (PNC)']}"
        else:
            valor = float(item.total)
        _estilar_celda(ws, fila, 3, valor, moneda=True, negrita=("Total" in item.grupo))
        filas_por_nombre[item.grupo] = fila
        fila += 1

    ws.merge_cells(start_row=fila, start_column=1, end_row=fila, end_column=7)
    nota = ws.cell(row=fila, column=1, value=cls.nota_diferencia_at)
    nota.font = _FONT_NEGRITA
    nota.fill = _FILL_OK
    nota.border = _BORDE_CELDA
    fila += 2

    for grupo in ["LIQUIDEZ", "SOLIDEZ", "SOLVENCIA", "ACTIVIDAD", "RENTABILIDAD"]:
        fila = _aplicar_subtitulo(ws, fila, f"Grupo: {grupo}", 7)
        fila = _escribir_cabecera(
            ws,
            fila,
            ["Ratio", "Fórmula", "Cálculo", "Resultado", "Óptimo", "Cumple", "Interpretación"],
        )
        for r in reporte.por_grupo(grupo):
            cumple_txt = "Sí" if r.cumple_optimo is True else ("No" if r.cumple_optimo is False else "—")
            _estilar_celda(ws, fila, 1, r.nombre, negrita=True)
            _estilar_celda(ws, fila, 2, r.formula, centrado=True)
            _estilar_celda(ws, fila, 3, r.calculo, centrado=True)
            _estilar_celda(ws, fila, 4, r.resultado_texto, centrado=True, negrita=True)
            _estilar_celda(ws, fila, 5, r.criterio_optimo, centrado=True)
            _estilar_celda(ws, fila, 6, cumple_txt, centrado=True)
            _estilar_celda(ws, fila, 7, r.interpretacion)
            fila += 1
        fila += 1

    _autoajustar_columnas(ws, ancho_min=12, ancho_max=48)


def _llenar_hoja_equivalente(ws: Worksheet, paquete: PaqueteEstadosFinancieros, tc: TipoCambio) -> None:
    """Hoja opcional con el equivalente en moneda extranjera (importes en S/ y en la moneda elegida)."""
    fila = _aplicar_titulo(ws, 1, f"EQUIVALENTE EN {tc.moneda} – {paquete.titulo}", 3)
    ws.merge_cells(start_row=fila, start_column=1, end_row=fila, end_column=3)
    c = ws.cell(row=fila, column=1, value=nota_tipo_cambio(tc))
    c.font = _FONT_NEGRITA
    c.fill = _FILL_OK
    c.border = _BORDE_CELDA
    fila += 2
    for seccion in secciones_equivalentes(paquete, tc):
        fila = _aplicar_subtitulo(ws, fila, seccion.titulo, 3)
        fila = _escribir_cabecera(ws, fila, ["Concepto", "Importe (S/)", f"Equivalente {tc.moneda}"])
        for f in seccion.filas:
            _estilar_celda(ws, fila, 1, f.etiqueta, es_total=f.es_total)
            _estilar_celda(ws, fila, 2, float(f.monto_pen), moneda=True, es_total=f.es_total)
            _estilar_celda(ws, fila, 3, float(f.equivalente), moneda=True, es_total=f.es_total)
            ws.cell(row=fila, column=3).number_format = f'"{tc.moneda} "#,##0.00;-"{tc.moneda} "#,##0.00'
            fila += 1
        fila += 1
    _autoajustar_columnas(ws)


def generar_workbook_excel(
    paquete: PaqueteEstadosFinancieros,
    reporte_ratios: ReporteRatios,
    tipo_cambio: TipoCambio | None = None,
) -> Workbook:
    """Construye un libro openpyxl con las 8 hojas de la Fase 7 (+ hoja de equivalente si hay tipo de cambio)."""
    wb = Workbook()
    ws_supuestos = wb.active
    assert ws_supuestos is not None
    ws_supuestos.title = "Supuestos"

    hojas: dict[str, Worksheet] = {"Supuestos": ws_supuestos}
    for nombre in HOJAS_EXCEL[1:]:
        hojas[nombre] = wb.create_sheet(title=nombre)

    _llenar_hoja_supuestos(hojas["Supuestos"], paquete, reporte_ratios)
    _llenar_hoja_balance(hojas["Balance inicial"], f"BALANCE INICIAL – {paquete.titulo}", paquete.balance_inicial)
    _llenar_hoja_asientos(hojas["Asientos"], paquete)
    _llenar_hoja_mayor(hojas["Libro mayor"], paquete)
    _llenar_hoja_egp(hojas["EGP"], paquete)
    _llenar_hoja_balance(hojas["Balance final"], f"BALANCE FINAL – {paquete.titulo}", paquete.balance_final)
    _llenar_hoja_flujo(hojas["Flujo de efectivo"], paquete)
    _llenar_hoja_ratios(hojas["Ratios"], paquete.titulo, reporte_ratios)
    if tipo_cambio is not None:
        ws_eq = wb.create_sheet(title=f"Equivalente {tipo_cambio.moneda}")
        _llenar_hoja_equivalente(ws_eq, paquete, tipo_cambio)
    return wb


def exportar_excel_bytes(
    paquete: PaqueteEstadosFinancieros,
    reporte_ratios: ReporteRatios,
    tipo_cambio: TipoCambio | None = None,
) -> bytes:
    """Genera el archivo .xlsx en memoria y devuelve sus bytes listos para descarga."""
    wb = generar_workbook_excel(paquete, reporte_ratios, tipo_cambio)
    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def exportar_excel_archivo(
    paquete: PaqueteEstadosFinancieros,
    reporte_ratios: ReporteRatios,
    ruta: Path | str,
    tipo_cambio: TipoCambio | None = None,
) -> Path:
    """Guarda el libro .xlsx en la ruta indicada y la devuelve."""
    destino = Path(ruta)
    destino.parent.mkdir(parents=True, exist_ok=True)
    wb = generar_workbook_excel(paquete, reporte_ratios, tipo_cambio)
    wb.save(destino)
    return destino
