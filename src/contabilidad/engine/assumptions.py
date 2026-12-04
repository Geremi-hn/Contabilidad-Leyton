"""Consolidación de supuestos, paquete completo de estados y línea de verificación."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Sequence

from pydantic import BaseModel, Field

from contabilidad.config import PRECISION_MONEDA

from contabilidad.domain.models import Asiento, CasoContable, SaldoInicial, Supuesto
from contabilidad.engine.cashflow import EstadoFlujoEfectivo, construir_flujo_efectivo
from contabilidad.engine.ledger import LibroMayor, construir_libro_mayor
from contabilidad.engine.statements import (
    BalanceGeneral,
    EstadoGananciasPerdidas,
    construir_balance_final,
    construir_balance_inicial,
    construir_egp,
)


class PaqueteEstadosFinancieros(BaseModel):
    """Contenedor completo de los entregables contables de un caso confirmado."""

    titulo: str
    empresa: str = ""
    periodo: str = ""
    fecha_inicial: str = ""
    fecha_cierre: str = ""
    tasa_ir_porcentaje: Decimal | None = None
    impuesto_renta_calculado: Decimal = Decimal("0.00")
    utilidad_despues_impuesto: Decimal | None = None
    supuestos: list[Supuesto] = Field(default_factory=list)
    saldos_iniciales: list[SaldoInicial] = Field(default_factory=list)
    asientos: list[Asiento] = Field(default_factory=list)
    libro_mayor: LibroMayor
    balance_inicial: BalanceGeneral
    egp: EstadoGananciasPerdidas
    balance_final: BalanceGeneral
    flujo_efectivo: EstadoFlujoEfectivo
    linea_verificacion: str


def consolidar_supuestos(
    caso: CasoContable,
    supuestos_extra: Sequence[Supuesto] = (),
) -> list[Supuesto]:
    """Combina y deduplica los supuestos y aclaraciones del caso."""
    vistos: set[tuple[str, str | None, str]] = set()
    resultado: list[Supuesto] = []
    for sup in list(caso.supuestos) + list(supuestos_extra):
        clave = (sup.categoria.value, sup.referencia, sup.descripcion)
        if clave not in vistos:
            vistos.add(clave)
            resultado.append(sup)
    return resultado


def generar_linea_verificacion(
    caso: CasoContable,
    mayor: LibroMayor,
    flujo: EstadoFlujoEfectivo,
) -> str:
    """Genera la línea obligatoria de verificación final (regla 12)."""
    excluidas_refs = ", ".join(op.simbolo_ref for op in caso.excluidas) or "ninguna"
    refs_estado = "completas" if mayor.referencias_completas else "incompletas"
    flujo_estado = (
        "saldo final = saldo cuenta 10"
        if flujo.cuadra_con_cuenta_10
        else "saldo final != saldo cuenta 10"
    )
    return (
        f"Operaciones del enunciado: {caso.total_operaciones_n} (excluidas: {excluidas_refs}) | "
        f"Asientos: {caso.total_asientos_esperados_m} | "
        f"Referencias en el mayor: {refs_estado} | "
        f"Flujo de efectivo: {flujo_estado}"
    )


def generar_paquete_estados_financieros(
    caso: CasoContable,
    *,
    supuestos_extra: Sequence[Supuesto] = (),
    empresa: str = "",
    periodo: str = "",
    fecha_inicial: str = "",
    fecha_cierre: str = "",
    tasa_ir_porcentaje: Decimal | int | str | None = None,
) -> PaqueteEstadosFinancieros:
    """Genera y valida Mayor, Balance Inicial, EGP, Balance Final, Flujo y Supuestos."""
    acumulados_extra = list(supuestos_extra)
    mayor = construir_libro_mayor(caso)
    balance_inicial = construir_balance_inicial(caso)
    egp = construir_egp(mayor)
    balance_final = construir_balance_final(
        caso,
        mayor,
        egp,
        supuestos_extra=acumulados_extra,
    )
    flujo = construir_flujo_efectivo(
        caso,
        mayor,
        balance_final,
        supuestos_extra=acumulados_extra,
    )

    tasa_ir_d: Decimal | None = None
    ir_calc = Decimal("0.00")
    udi_calc: Decimal | None = None
    if tasa_ir_porcentaje is not None and str(tasa_ir_porcentaje).strip() != "":
        tasa_ir_d = Decimal(str(tasa_ir_porcentaje).replace(",", ".").strip())
        if egp.utilidad_del_ejercicio > Decimal("0.00"):
            ir_calc = (
                egp.utilidad_del_ejercicio * tasa_ir_d / Decimal("100")
            ).quantize(PRECISION_MONEDA, rounding=ROUND_HALF_UP)
        else:
            ir_calc = Decimal("0.00")
        udi_calc = egp.utilidad_del_ejercicio - ir_calc

    supuestos_finales = consolidar_supuestos(caso, acumulados_extra)
    linea = generar_linea_verificacion(caso, mayor, flujo)

    return PaqueteEstadosFinancieros(
        titulo=caso.titulo,
        empresa=empresa,
        periodo=periodo,
        fecha_inicial=fecha_inicial,
        fecha_cierre=fecha_cierre,
        tasa_ir_porcentaje=tasa_ir_d,
        impuesto_renta_calculado=ir_calc,
        utilidad_despues_impuesto=udi_calc,
        supuestos=supuestos_finales,
        saldos_iniciales=list(caso.saldos_iniciales),
        asientos=list(caso.asientos),
        libro_mayor=mayor,
        balance_inicial=balance_inicial,
        egp=egp,
        balance_final=balance_final,
        flujo_efectivo=flujo,
        linea_verificacion=linea,
    )
