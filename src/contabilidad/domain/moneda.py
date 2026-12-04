"""Monedas y tipo de cambio.

El motor contable trabaja siempre en la moneda base (PEN). El tipo de cambio solo se usa para mostrar
equivalentes; la ÚNICA conversión permitida es ``convertir_desde_pen``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from contabilidad.config import (
    DECIMALES_TASA_MAX,
    MONEDA_BASE,
    MONEDAS_EXTRANJERAS,
    PRECISION_MONEDA,
)

__all__ = [
    "MONEDA_BASE",
    "MONEDAS_EXTRANJERAS",
    "TipoCambio",
    "convertir_desde_pen",
    "formatear_tasa",
    "validar_moneda",
    "validar_tasa",
    "parsear_tasa_texto",
    "TASA_MAXIMA",
    "texto_tipo_cambio",
]


@dataclass(frozen=True)
class TipoCambio:
    """Tasa registrada: soles por 1 unidad de ``moneda``. ``id`` identifica la fila (para cachés)."""

    moneda: str
    tasa: Decimal
    fecha_registro: str
    registrado_por: str
    id: int = 0
    nota: str = ""


def validar_moneda(moneda: object) -> str:
    """Devuelve el código en mayúsculas si está en la lista permitida y no es la moneda base."""
    if not isinstance(moneda, str):
        raise ValueError("La moneda debe ser un código de texto.")
    codigo = moneda.strip().upper()
    if codigo == MONEDA_BASE:
        raise ValueError(f"{MONEDA_BASE} es la moneda base; no admite tipo de cambio.")
    if codigo not in MONEDAS_EXTRANJERAS:
        raise ValueError(f"Moneda no permitida: {moneda!r}. Permitidas: {', '.join(MONEDAS_EXTRANJERAS)}.")
    return codigo


TASA_MAXIMA = Decimal("10000")
# Solo texto decimal ASCII plano: sin signo, sin exponente, sin dígitos Unicode (re.ASCII + [0-9]).
_RE_TASA_TEXTO = re.compile(r"^[0-9]{1,6}(\.[0-9]{1,6})?\Z")


def parsear_tasa_texto(texto: object) -> Decimal:
    """Texto -> Decimal validado. Solo dígitos ASCII 0-9: 1 a 6 enteros y hasta 6 decimales (sin float)."""
    if not isinstance(texto, str) or not _RE_TASA_TEXTO.match(texto.strip()):
        raise ValueError("La tasa debe ser un número decimal con dígitos 0-9 (p. ej. 3.75), sin signo ni notación científica.")
    return validar_tasa(Decimal(texto.strip()))


def validar_tasa(tasa: object) -> Decimal:
    """Exige Decimal finito, > 0 y con máximo ``DECIMALES_TASA_MAX`` decimales (rechaza float, NaN, Infinity)."""
    if isinstance(tasa, bool) or not isinstance(tasa, Decimal):
        raise ValueError("La tasa debe ser un Decimal (no float, int ni texto).")
    if not tasa.is_finite():
        raise ValueError("La tasa debe ser un número finito.")
    if tasa <= 0:
        raise ValueError("La tasa debe ser mayor que cero.")
    if tasa > TASA_MAXIMA:
        raise ValueError(f"La tasa no puede superar {TASA_MAXIMA}.")
    if -tasa.as_tuple().exponent > DECIMALES_TASA_MAX:
        raise ValueError(f"La tasa admite como máximo {DECIMALES_TASA_MAX} decimales.")
    return tasa


def convertir_desde_pen(monto_pen: Decimal, tasa: Decimal) -> Decimal:
    """Única función de conversión: ``monto_pen / tasa`` redondeado a PRECISION_MONEDA (ROUND_HALF_UP)."""
    if isinstance(monto_pen, float) or isinstance(tasa, float):
        raise ValueError("No se admiten float en la conversión de moneda.")
    monto = Decimal(monto_pen)
    divisor = Decimal(tasa)
    if not divisor.is_finite() or divisor <= 0:
        raise ValueError("La tasa debe ser un número finito mayor que cero.")
    return (monto / divisor).quantize(PRECISION_MONEDA, rounding=ROUND_HALF_UP)


def formatear_tasa(tasa: Decimal) -> str:
    """Texto de la tasa con al menos 4 decimales (p. ej. 3.7500)."""
    return f"{tasa:.4f}" if -tasa.as_tuple().exponent <= 4 else f"{tasa:f}"


def texto_tipo_cambio(tc: TipoCambio) -> str:
    """Texto estándar de la tasa: '1 USD = S/ 3.7500 (registrado 2026-12-04 por admin)'."""
    return (
        f"1 {tc.moneda} = S/ {formatear_tasa(tc.tasa)} "
        f"(registrado {tc.fecha_registro[:10]} por {tc.registrado_por})"
    )
