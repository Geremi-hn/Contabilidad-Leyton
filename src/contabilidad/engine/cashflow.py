"""Estado de Flujo de Efectivo construido exclusivamente desde la Cuenta T de la 10."""

from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, Field

from contabilidad.config import CUENTA_EFECTIVO, CUENTA_IGV
from contabilidad.domain.exceptions import PartidaDobleError
from contabilidad.domain.models import (
    ActividadFlujo,
    Asiento,
    CasoContable,
    CategoriaSupuesto,
    LineaAsiento,
    Supuesto,
)
from contabilidad.engine.accounting import redondear_moneda
from contabilidad.engine.ledger import LibroMayor
from contabilidad.engine.statements import BalanceGeneral

_CUENTAS_INVERSION = frozenset({"11", "30", "31", "32", "33", "34", "35"})
_CUENTAS_FINANCIAMIENTO = frozenset({"44", "45", "50", "51", "52", "67"})
_CUENTAS_COBRO_MONETARIO = frozenset({"10", "12", "13", "14", "16", "17"})
_CUENTAS_PAGO_MONETARIO = frozenset({"10", "40", "41", "42", "43", "44", "45", "46", "47"})


class LineaFlujoEfectivo(BaseModel):
    """Línea individual dentro de una actividad del Estado de Flujo de Efectivo."""

    descripcion: str
    referencia: str
    monto: Decimal  # Positivo en entradas, negativo en salidas


class SeccionFlujo(BaseModel):
    """Bloque A (Operación), B (Inversión) o C (Financiamiento)."""

    nombre: str
    entradas: list[LineaFlujoEfectivo] = Field(default_factory=list)
    salidas: list[LineaFlujoEfectivo] = Field(default_factory=list)
    total_entradas: Decimal = Decimal("0.00")
    total_salidas: Decimal = Decimal("0.00")
    saldo: Decimal = Decimal("0.00")
    sin_movimiento: bool = True


class EstadoFlujoEfectivo(BaseModel):
    """Estado de Flujo de Efectivo completo cuadrado con el saldo de la cuenta 10."""

    saldo_inicial: Decimal = Decimal("0.00")
    operacion: SeccionFlujo
    inversion: SeccionFlujo
    financiamiento: SeccionFlujo
    saldo_final: Decimal = Decimal("0.00")
    saldo_cuenta_10: Decimal = Decimal("0.00")
    cuadra_con_cuenta_10: bool = False


def _inferir_actividad(
    asiento: Asiento,
    linea_10: LineaAsiento,
    supuestos_extra: list[Supuesto] | None,
) -> ActividadFlujo:
    """Determina la actividad (Operación, Inversión o Financiamiento) de un movimiento en 10."""
    if linea_10.actividad_flujo != ActividadFlujo.NO_APLICA:
        return linea_10.actividad_flujo

    codigos = {l.cuenta_codigo for l in asiento.lineas if l.cuenta_codigo != CUENTA_EFECTIVO}
    if codigos & _CUENTAS_FINANCIAMIENTO:
        actividad = ActividadFlujo.FINANCIAMIENTO
    elif codigos & _CUENTAS_INVERSION:
        actividad = ActividadFlujo.INVERSION
    else:
        actividad = ActividadFlujo.OPERACION

    if supuestos_extra is not None:
        supuestos_extra.append(
            Supuesto(
                categoria=CategoriaSupuesto.FLUJO_CLASIFICACION,
                referencia=asiento.referencia,
                descripcion=(
                    f"El movimiento de caja de la operación {asiento.referencia} se clasificó "
                    f"en Actividades de {actividad.value.capitalize()} por sus cuentas contrapartida."
                ),
            )
        )
    return actividad


def _procesar_entrada_10(
    asiento: Asiento,
    linea_10: LineaAsiento,
    actividad: ActividadFlujo,
    entradas_por_act: dict[ActividadFlujo, list[LineaFlujoEfectivo]],
    por_igv_items: list[tuple[str, Decimal]],
) -> None:
    """Separa el IGV cobrado ('Por IGV') de la base neta de entrada."""
    monto = linea_10.debe
    igv_haber = sum(
        (l.haber for l in asiento.lineas if l.cuenta_codigo == CUENTA_IGV and l.es_igv and l.haber > Decimal("0")),
        Decimal("0.00"),
    )

    igv_efectivo = Decimal("0.00")
    if igv_haber > Decimal("0.00"):
        total_cobros = sum(
            (l.debe for l in asiento.lineas if l.cuenta_codigo in _CUENTAS_COBRO_MONETARIO and l.debe > Decimal("0")),
            Decimal("0.00"),
        )
        base_ratio = total_cobros if total_cobros > Decimal("0.00") else monto
        igv_efectivo = min(monto, redondear_moneda(igv_haber * monto / base_ratio))

    neto = monto - igv_efectivo
    if igv_efectivo > Decimal("0.00"):
        por_igv_items.append((asiento.referencia, igv_efectivo))
    if neto > Decimal("0.00"):
        entradas_por_act[actividad].append(
            LineaFlujoEfectivo(
                descripcion=asiento.glosa,
                referencia=asiento.referencia,
                monto=neto,
            )
        )


def _procesar_salida_10(
    asiento: Asiento,
    linea_10: LineaAsiento,
    actividad: ActividadFlujo,
    salidas_por_act: dict[ActividadFlujo, list[LineaFlujoEfectivo]],
    pago_igv_items: list[tuple[str, Decimal]],
) -> None:
    """Separa el IGV pagado ('Pago de IGV') y divide capital/intereses si coexisten."""
    monto = linea_10.haber
    otras_debe = [l for l in asiento.lineas if l.debe > Decimal("0.00") and l.cuenta_codigo != CUENTA_EFECTIVO]

    # Caso 1: Pago directo de IGV / tributo por pagar (solo Debe 40)
    if otras_debe and all(l.cuenta_codigo == CUENTA_IGV and l.es_igv for l in otras_debe):
        pago_igv_items.append((asiento.referencia, monto))
        return

    # Caso 2: Pago mixto de préstamo (capital 45 + intereses 67)
    if actividad == ActividadFlujo.FINANCIAMIENTO:
        debe_45 = sum((l.debe for l in otras_debe if l.cuenta_codigo == "45"), Decimal("0.00"))
        debe_67 = sum((l.debe for l in otras_debe if l.cuenta_codigo == "67"), Decimal("0.00"))
        if debe_45 > Decimal("0.00") and debe_67 > Decimal("0.00") and (debe_45 + debe_67) == monto:
            salidas_por_act[ActividadFlujo.FINANCIAMIENTO].append(
                LineaFlujoEfectivo(
                    descripcion="Amortización de capital de préstamo",
                    referencia=asiento.referencia,
                    monto=-debe_45,
                )
            )
            salidas_por_act[ActividadFlujo.FINANCIAMIENTO].append(
                LineaFlujoEfectivo(
                    descripcion="Pago de intereses financieros",
                    referencia=asiento.referencia,
                    monto=-debe_67,
                )
            )
            return

    # Caso 3: Compra o gasto con IGV crédito fiscal separado en "Pago de IGV" (Operación)
    igv_debe = sum(
        (l.debe for l in otras_debe if l.cuenta_codigo == CUENTA_IGV and l.es_igv),
        Decimal("0.00"),
    )
    igv_efectivo = Decimal("0.00")
    if igv_debe > Decimal("0.00"):
        total_pagos = sum(
            (l.haber for l in asiento.lineas if l.cuenta_codigo in _CUENTAS_PAGO_MONETARIO and l.haber > Decimal("0")),
            Decimal("0.00"),
        )
        base_ratio = total_pagos if total_pagos > Decimal("0.00") else monto
        igv_efectivo = min(monto, redondear_moneda(igv_debe * monto / base_ratio))

    neto = monto - igv_efectivo
    if igv_efectivo > Decimal("0.00"):
        pago_igv_items.append((asiento.referencia, igv_efectivo))
    if neto > Decimal("0.00"):
        salidas_por_act[actividad].append(
            LineaFlujoEfectivo(
                descripcion=asiento.glosa,
                referencia=asiento.referencia,
                monto=-neto,
            )
        )


def _construir_seccion(
    nombre: str,
    entradas: list[LineaFlujoEfectivo],
    salidas: list[LineaFlujoEfectivo],
) -> SeccionFlujo:
    total_e = sum((l.monto for l in entradas), Decimal("0.00"))
    total_s = sum((l.monto for l in salidas), Decimal("0.00"))
    return SeccionFlujo(
        nombre=nombre,
        entradas=entradas,
        salidas=salidas,
        total_entradas=total_e,
        total_salidas=total_s,
        saldo=total_e + total_s,
        sin_movimiento=(not entradas and not salidas),
    )


def construir_flujo_efectivo(
    caso: CasoContable,
    mayor: LibroMayor,
    balance_final: BalanceGeneral,
    *,
    supuestos_extra: list[Supuesto] | None = None,
) -> EstadoFlujoEfectivo:
    """Construye el Flujo de Efectivo exclusivamente desde la Cuenta T 10 y verifica cuadre."""
    saldo_inicial = sum(
        (s.monto for s in caso.saldos_iniciales if s.cuenta_codigo == CUENTA_EFECTIVO),
        Decimal("0.00"),
    )

    entradas_por_act: dict[ActividadFlujo, list[LineaFlujoEfectivo]] = {
        ActividadFlujo.OPERACION: [],
        ActividadFlujo.INVERSION: [],
        ActividadFlujo.FINANCIAMIENTO: [],
    }
    salidas_por_act: dict[ActividadFlujo, list[LineaFlujoEfectivo]] = {
        ActividadFlujo.OPERACION: [],
        ActividadFlujo.INVERSION: [],
        ActividadFlujo.FINANCIAMIENTO: [],
    }
    por_igv_items: list[tuple[str, Decimal]] = []
    pago_igv_items: list[tuple[str, Decimal]] = []

    for asiento in caso.asientos:
        for linea in asiento.lineas:
            if linea.cuenta_codigo != CUENTA_EFECTIVO:
                continue
            actividad = _inferir_actividad(asiento, linea, supuestos_extra)
            if actividad == ActividadFlujo.NO_APLICA:
                actividad = ActividadFlujo.OPERACION
            if linea.debe > Decimal("0.00"):
                _procesar_entrada_10(asiento, linea, actividad, entradas_por_act, por_igv_items)
            elif linea.haber > Decimal("0.00"):
                _procesar_salida_10(asiento, linea, actividad, salidas_por_act, pago_igv_items)

    if por_igv_items:
        refs_por = ", ".join(dict.fromkeys(r for r, _ in por_igv_items))
        total_por = sum((m for _, m in por_igv_items), Decimal("0.00"))
        entradas_por_act[ActividadFlujo.OPERACION].append(
            LineaFlujoEfectivo(descripcion="Por IGV", referencia=refs_por, monto=total_por)
        )

    if pago_igv_items:
        refs_pago = ", ".join(dict.fromkeys(r for r, _ in pago_igv_items))
        total_pago = sum((m for _, m in pago_igv_items), Decimal("0.00"))
        salidas_por_act[ActividadFlujo.OPERACION].append(
            LineaFlujoEfectivo(descripcion="Pago de IGV", referencia=refs_pago, monto=-total_pago)
        )

    sec_op = _construir_seccion(
        "A. Actividades de Operación",
        entradas_por_act[ActividadFlujo.OPERACION],
        salidas_por_act[ActividadFlujo.OPERACION],
    )
    sec_inv = _construir_seccion(
        "B. Actividades de Inversión",
        entradas_por_act[ActividadFlujo.INVERSION],
        salidas_por_act[ActividadFlujo.INVERSION],
    )
    sec_fin = _construir_seccion(
        "C. Actividades de Financiamiento",
        entradas_por_act[ActividadFlujo.FINANCIAMIENTO],
        salidas_por_act[ActividadFlujo.FINANCIAMIENTO],
    )

    saldo_final = saldo_inicial + sec_op.saldo + sec_inv.saldo + sec_fin.saldo
    saldo_cuenta_10 = mayor.saldo_neto_deudor(CUENTA_EFECTIVO)
    saldo_balance_10 = next(
        (l.monto for l in balance_final.activos if l.cuenta_codigo == CUENTA_EFECTIVO),
        Decimal("0.00"),
    )

    if saldo_final != saldo_cuenta_10 or saldo_final != saldo_balance_10:
        raise PartidaDobleError(
            f"El Flujo de Efectivo no cuadra con la cuenta 10: "
            f"Flujo={saldo_final}, T(10)={saldo_cuenta_10}, Balance(10)={saldo_balance_10}."
        )

    return EstadoFlujoEfectivo(
        saldo_inicial=saldo_inicial,
        operacion=sec_op,
        inversion=sec_inv,
        financiamiento=sec_fin,
        saldo_final=saldo_final,
        saldo_cuenta_10=saldo_cuenta_10,
        cuadra_con_cuenta_10=True,
    )
