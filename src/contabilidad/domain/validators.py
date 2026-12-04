"""Validadores de reglas contables duras (inviolables en todo el sistema)."""

from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING, Iterable, Sequence

from contabilidad.domain.exceptions import (
    ConteoOperacionesError,
    OperacionExcluidaError,
    PartidaDobleError,
    ReglaContableError,
)
from contabilidad.domain.pcge import LadoContable

if TYPE_CHECKING:
    from contabilidad.domain.models import (
        Asiento,
        CasoContable,
        LineaAsiento,
        SaldoInicial,
        TipoAsiento,
    )

TIPOS_ASIENTO_PROHIBIDOS = frozenset(
    {"APERTURA", "CIERRE", "AJUSTE", "REGULARIZACION", "RECLASIFICACION"}
)


def validar_tipo_asiento_permitido(tipo_asiento: TipoAsiento | str) -> None:
    """Rechaza cualquier intento de crear asientos de apertura, cierre, ajuste o reclasificación."""
    valor = tipo_asiento.value if hasattr(tipo_asiento, "value") else str(tipo_asiento)
    if valor in TIPOS_ASIENTO_PROHIBIDOS:
        raise ReglaContableError(
            f"Tipo de asiento '{valor}' prohibido: no se permiten asientos de apertura, "
            "cierre, ajuste, regularización ni reclasificación."
        )


def validar_partida_doble(lineas: Sequence[LineaAsiento]) -> tuple[Decimal, Decimal]:
    """Verifica mínimo 2 líneas y cuadre exacto Debe == Haber > 0."""
    if len(lineas) < 2:
        raise PartidaDobleError("Un asiento contable debe tener al menos 2 líneas.")
    total_debe = sum((linea.debe for linea in lineas), Decimal("0.00"))
    total_haber = sum((linea.haber for linea in lineas), Decimal("0.00"))
    if total_debe <= Decimal("0.00") or total_haber <= Decimal("0.00"):
        raise PartidaDobleError("El total del Debe y del Haber debe ser mayor que cero.")
    if total_debe != total_haber:
        raise PartidaDobleError(
            f"Asiento descuadrado: Debe ({total_debe}) != Haber ({total_haber})."
        )
    return total_debe, total_haber


def validar_equilibrio_saldos_iniciales(saldos: Iterable[SaldoInicial]) -> tuple[Decimal, Decimal]:
    """Valida que los saldos iniciales cuadren (Debe == Haber) sin letras repetidas."""
    lista = list(saldos)
    if not lista:
        return Decimal("0.00"), Decimal("0.00")

    letras_vistas: set[str] = set()
    total_debe = Decimal("0.00")
    total_haber = Decimal("0.00")
    for saldo in lista:
        if saldo.letra in letras_vistas:
            raise ReglaContableError(f"Letra de saldo inicial duplicada: '{saldo.letra}'.")
        letras_vistas.add(saldo.letra)
        if saldo.lado == LadoContable.DEBE:
            total_debe += saldo.monto
        else:
            total_haber += saldo.monto

    if total_debe != total_haber:
        raise PartidaDobleError(
            f"Los saldos iniciales no cuadran: Activos/Debe ({total_debe}) != "
            f"Pasivo+Patrimonio+Correctoras/Haber ({total_haber})."
        )
    return total_debe, total_haber


def validar_registro_asiento_en_caso(caso: CasoContable, asiento: Asiento) -> None:
    """Valida que el asiento pueda incorporarse al caso respetando exclusiones y unicidad."""
    validar_tipo_asiento_permitido(asiento.tipo_asiento)

    if asiento.es_cv_independiente:
        if any(a.es_cv_independiente for a in caso.asientos):
            raise ConteoOperacionesError(
                "Ya existe un asiento de costo de ventas independiente ('CV') en el caso."
            )
        return

    assert asiento.numero_operacion is not None
    op = caso.obtener_operacion(asiento.numero_operacion)
    if op is None:
        raise ConteoOperacionesError(
            f"La operación {asiento.numero_operacion} ({asiento.referencia}) no existe en el caso."
        )
    if op.excluida:
        raise OperacionExcluidaError(
            f"La operación {op.numero_original} ({op.simbolo_ref}) está excluida "
            "y no puede llevar asiento."
        )
    if any(
        not a.es_cv_independiente and a.numero_operacion == asiento.numero_operacion
        for a in caso.asientos
    ):
        raise ConteoOperacionesError(
            f"La operación {asiento.numero_operacion} ({asiento.referencia}) ya tiene un asiento; "
            "solo se permite un asiento por operación."
        )


def validar_completitud_asientos(caso: CasoContable) -> None:
    """Verifica que M = N - E y que las referencias coincidan exactamente con las activas."""
    numeros_activos = [op.numero_original for op in caso.operaciones_activas]
    numeros_excluidos = {op.numero_original for op in caso.excluidas}

    asientos_operacion = [a for a in caso.asientos if not a.es_cv_independiente]
    numeros_registrados = [
        a.numero_operacion for a in asientos_operacion if a.numero_operacion is not None
    ]

    for num in numeros_registrados:
        if num in numeros_excluidos:
            raise OperacionExcluidaError(
                f"Se encontró un asiento para la operación excluida {num}."
            )

    if len(numeros_registrados) != len(set(numeros_registrados)):
        raise ConteoOperacionesError("Existen números de operación repetidos en los asientos.")

    esperados = set(numeros_activos)
    registrados = set(numeros_registrados)
    faltantes = sorted(esperados - registrados)
    sobrantes = sorted(registrados - esperados)
    if faltantes or sobrantes or len(asientos_operacion) != caso.total_asientos_esperados_m:
        raise ConteoOperacionesError(
            f"Conteo M = N - E inválido (esperados={caso.total_asientos_esperados_m}, "
            f"registrados={len(asientos_operacion)}). Faltantes={faltantes}, sobrantes={sobrantes}."
        )
