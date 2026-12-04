"""Generación de explicaciones didácticas para la confirmación de asientos."""

from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING

from contabilidad.domain.models import CategoriaSupuesto, LineaAsiento
from contabilidad.nlp.extractor import extraer_datos, ModoIGV
from contabilidad.nlp.rules import TipoOperacion

if TYPE_CHECKING:
    from contabilidad.ui.state import ItemOperacionUI

_ETIQUETAS_TIPO: dict[TipoOperacion, str] = {
    TipoOperacion.COMPRA_MERCADERIAS: "compra de existencias",
    TipoOperacion.VENTA_MERCADERIAS: "venta de mercaderías",
    TipoOperacion.CONSUMO_EXISTENCIAS: "consumo de existencias (costo de ventas)",
    TipoOperacion.PLANILLA_REMUNERACIONES: "planilla de remuneraciones",
    TipoOperacion.PRESTAMO_RECIBIDO: "préstamo recibido",
    TipoOperacion.PAGO_PRESTAMO: "pago / amortización de préstamo",
    TipoOperacion.COBRO_CXC: "cobro de cuentas por cobrar",
    TipoOperacion.PAGO_CXP: "pago de cuentas por pagar",
    TipoOperacion.GASTO_SERVICIOS: "gasto por servicios prestados por terceros",
    TipoOperacion.DEPRECIACION_AMORTIZACION: "depreciación / amortización del ejercicio",
    TipoOperacion.COMPRA_ACTIVO_FIJO: "compra de activo fijo / intangible",
    TipoOperacion.GASTO_TRIBUTOS: "gasto por tributos",
    TipoOperacion.PAGO_IMPUESTO_IGV: "pago de tributos / IGV",
    TipoOperacion.GASTO_ANTICIPADO: "gasto contratado por anticipado",
    TipoOperacion.APORTE_CAPITAL: "aporte de capital",
    TipoOperacion.OTRO_INGRESO_A_70: "otro ingreso registrado en cuenta 70",
    TipoOperacion.VENTA_INVERSIONES: "venta de inversiones financieras",
    TipoOperacion.OTROS_GASTOS_GESTION: "otros gastos de gestión",
    TipoOperacion.RESERVA_UTILIDADES: "reserva de utilidades de ejercicios anteriores",
    TipoOperacion.DEVENGO_DIFERIDO: "devengo de activos diferidos",
    TipoOperacion.DESCONOCIDA: "operación contable",
}

_CUENTAS_CREDITO = {"12", "14", "16", "17", "41", "42", "45", "46", "47"}


def obtener_subtitulo_fuente(fuente_prediccion: str, version_modelo: str) -> str:
    """Devuelve el subtítulo amigable que indica cómo se armó el asiento propuesto."""
    fuente = (fuente_prediccion or "").upper()
    if fuente == "REGLAS":
        return "Armado con las reglas de tu profesor."
    if fuente == "MEMORIA":
        return f"Armado con tus correcciones aprendidas ({version_modelo})."
    if fuente == "ML":
        return f"Armado con el modelo aprendido ({version_modelo})."
    return "Armado automáticamente."


def _formatear_porcentaje(monto_parte: Decimal, total: Decimal) -> str:
    if total <= Decimal("0.00"):
        return "0%"
    pct = (monto_parte * Decimal("100") / total).quantize(Decimal("0.01"))
    if pct == pct.to_integral_value():
        return f"{int(pct)}%"
    return f"{pct.normalize():f}%"


def _linea_principal(
    tipo: TipoOperacion,
    lineas: list[LineaAsiento],
) -> LineaAsiento | None:
    if not lineas:
        return None
    if tipo == TipoOperacion.COMPRA_MERCADERIAS:
        for cod in ("20", "24", "25"):
            for l in lineas:
                if l.cuenta_codigo == cod and l.debe > Decimal("0.00"):
                    return l
    if tipo in {TipoOperacion.VENTA_MERCADERIAS, TipoOperacion.OTRO_INGRESO_A_70}:
        for l in lineas:
            if l.cuenta_codigo == "70" and l.haber > Decimal("0.00"):
                return l
    if tipo == TipoOperacion.CONSUMO_EXISTENCIAS:
        for l in lineas:
            if l.cuenta_codigo == "69" and l.debe > Decimal("0.00"):
                return l
    for l in lineas:
        if l.cuenta_codigo not in {"10", "40", "60", "61"}:
            return l
    return lineas[0]


def construir_explicacion_montos(
    item: ItemOperacionUI,
    lineas_actuales: list[LineaAsiento],
) -> list[str]:
    """Construye viñetas didácticas explicando de dónde sale cada monto del asiento."""
    tipo = item.tipo_operacion
    etiqueta = _ETIQUETAS_TIPO.get(tipo, "operación contable")
    principal = _linea_principal(tipo, lineas_actuales)
    if principal is not None:
        v1 = (
            f"Operación reconocida: {etiqueta} "
            f"({principal.cuenta_codigo} {principal.cuenta_nombre})."
        )
    else:
        v1 = f"Operación reconocida: {etiqueta}."

    vinetas: list[str] = [v1]

    if not lineas_actuales:
        for sup in item.supuestos:
            vinetas.append(sup.descripcion)
        return vinetas

    # Detección de base, IGV y total sobre las líneas actuales
    datos = extraer_datos(item.operacion.texto)
    es_venta = tipo in {TipoOperacion.VENTA_MERCADERIAS, TipoOperacion.OTRO_INGRESO_A_70}

    igv = Decimal("0.00")
    base = Decimal("0.00")

    if es_venta:
        igv = sum(
            (l.haber for l in lineas_actuales if l.cuenta_codigo == "40" and l.haber > Decimal("0.00")),
            Decimal("0.00"),
        )
        base = sum(
            (l.haber for l in lineas_actuales if l.cuenta_codigo == "70" and l.haber > Decimal("0.00")),
            Decimal("0.00"),
        )
    else:
        igv = sum(
            (l.debe for l in lineas_actuales if l.cuenta_codigo == "40" and l.debe > Decimal("0.00")),
            Decimal("0.00"),
        )
        if tipo == TipoOperacion.COMPRA_MERCADERIAS:
            base = sum(
                (
                    l.debe
                    for l in lineas_actuales
                    if l.cuenta_codigo in {"20", "24", "25"} and l.debe > Decimal("0.00")
                ),
                Decimal("0.00"),
            )
        elif principal is not None:
            base = principal.debe if principal.debe > Decimal("0.00") else principal.haber

    total_op = base + igv
    if base > Decimal("0.00") and igv > Decimal("0.00"):
        if datos.modo_igv == ModoIGV.INCLUIDO:
            vinetas.append(
                f"Total: {total_op:,.2f} (IGV incluido). "
                f"Valor = {total_op:,.2f} ÷ 1.18 = {base:,.2f}. "
                f"IGV = {igv:,.2f}."
            )
        else:
            vinetas.append(
                f"Valor: {base:,.2f} (dato de la descripción). "
                f"IGV = 18% × {base:,.2f} = {igv:,.2f}. Total = {total_op:,.2f}."
            )
    elif base > Decimal("0.00") and tipo not in {
        TipoOperacion.COBRO_CXC,
        TipoOperacion.PAGO_CXP,
        TipoOperacion.PAGO_PRESTAMO,
        TipoOperacion.PRESTAMO_RECIBIDO,
        TipoOperacion.PAGO_IMPUESTO_IGV,
    }:
        vinetas.append(f"Valor: {base:,.2f} (dato de la descripción, sin IGV).")

    # Costo de ventas integrado en ventas o consumo
    cv_lineas = [l for l in lineas_actuales if l.cuenta_codigo == "69" and l.debe > Decimal("0.00")]
    if cv_lineas and tipo == TipoOperacion.VENTA_MERCADERIAS:
        cv_monto = sum((l.debe for l in cv_lineas), Decimal("0.00"))
        vinetas.append(
            f"Costo de ventas integrado: {cv_monto:,.2f} en 69 Costo de ventas (Debe) contra 20 Mercaderías (Haber)."
        )

    # Desglose de forma de pago o cobro (cuenta 10 y cuentas por cobrar/pagar)
    if es_venta:
        movs_ef = [l for l in lineas_actuales if l.cuenta_codigo == "10" and l.debe > Decimal("0.00")]
        movs_cred = [
            l for l in lineas_actuales if l.cuenta_codigo in _CUENTAS_CREDITO and l.debe > Decimal("0.00")
        ]
    elif tipo in {TipoOperacion.PRESTAMO_RECIBIDO, TipoOperacion.APORTE_CAPITAL, TipoOperacion.COBRO_CXC}:
        movs_ef = [l for l in lineas_actuales if l.cuenta_codigo == "10" and l.debe > Decimal("0.00")]
        movs_cred = []
    else:
        movs_ef = [l for l in lineas_actuales if l.cuenta_codigo == "10" and l.haber > Decimal("0.00")]
        movs_cred = [
            l for l in lineas_actuales if l.cuenta_codigo in _CUENTAS_CREDITO and l.haber > Decimal("0.00")
        ]

    monto_ef = sum((l.debe if l.debe > Decimal("0.00") else l.haber for l in movs_ef), Decimal("0.00"))
    monto_cred = sum((l.debe if l.debe > Decimal("0.00") else l.haber for l in movs_cred), Decimal("0.00"))
    base_pago = monto_ef + monto_cred

    if monto_ef > Decimal("0.00") and monto_cred > Decimal("0.00") and movs_cred:
        pct_ef = _formatear_porcentaje(monto_ef, base_pago)
        cta_c = movs_cred[0]
        vinetas.append(
            f"{pct_ef} en efectivo = {pct_ef} × {base_pago:,.2f} = {monto_ef:,.2f} (cuenta 10). "
            f"El resto, {monto_cred:,.2f}, queda en la {cta_c.cuenta_codigo} {cta_c.cuenta_nombre}."
        )
    elif monto_ef > Decimal("0.00") and monto_cred == Decimal("0.00"):
        es_default = any(s.categoria == CategoriaSupuesto.EFECTIVO_DEFAULT for s in item.supuestos)
        verbo = "Cobro" if (es_venta or tipo in {TipoOperacion.COBRO_CXC, TipoOperacion.PRESTAMO_RECIBIDO}) else "Pago"
        if es_default:
            vinetas.append(
                f"{verbo} 100% en efectivo = {monto_ef:,.2f} (cuenta 10), por no indicarse crédito expreso (regla 4B)."
            )
        else:
            vinetas.append(f"{verbo} 100% en efectivo = {monto_ef:,.2f} (cuenta 10).")
    elif monto_cred > Decimal("0.00") and monto_ef == Decimal("0.00") and movs_cred:
        cta_c = movs_cred[0]
        vinetas.append(
            f"100% al crédito = {monto_cred:,.2f} en la {cta_c.cuenta_codigo} {cta_c.cuenta_nombre}."
        )

    # Regla de formato aplicada
    tiene_60 = any(l.cuenta_codigo == "60" for l in lineas_actuales)
    tiene_61 = any(l.cuenta_codigo == "61" for l in lineas_actuales)
    if tipo == TipoOperacion.COMPRA_MERCADERIAS and tiene_60 and tiene_61 and principal is not None:
        vinetas.append(
            f"Formato del profesor: {principal.cuenta_codigo} {principal.cuenta_nombre} por el valor, "
            "40 por el IGV y las cuentas de tránsito 60 y 61 con el mismo valor en el Debe y en el Haber."
        )
    elif tipo == TipoOperacion.VENTA_MERCADERIAS:
        vinetas.append(
            "Formato del profesor: cuenta 70 Ventas para ingresos del elemento 7, 40 por el IGV y "
            "69/20 integrado cuando hay costo de ventas."
        )

    for sup in item.supuestos:
        if sup.categoria == CategoriaSupuesto.EFECTIVO_DEFAULT and monto_ef > Decimal("0.00"):
            continue
        if sup.descripcion not in vinetas:
            vinetas.append(sup.descripcion)

    return vinetas
