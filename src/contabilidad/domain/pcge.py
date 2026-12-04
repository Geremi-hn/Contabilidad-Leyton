"""Catálogo oficial de cuentas de 2 dígitos del PCGE peruano (elementos 1-6 y 70)."""

from __future__ import annotations

import json
from enum import Enum
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel

from contabilidad.config import RUTA_CATALOGO_PCGE
from contabilidad.domain.exceptions import CuentaInvalidaError


class NaturalezaCuenta(str, Enum):
    """Naturaleza contable de una cuenta del PCGE."""

    DEUDORA = "DEUDORA"
    ACREEDORA = "ACREEDORA"


class LadoContable(str, Enum):
    """Lado de registro en un asiento o cuenta T."""

    DEBE = "DEBE"
    HABER = "HABER"


class GrupoRatio(str, Enum):
    """Clasificación de cuentas para cálculo de ratios según reglas del curso."""

    AC = "AC"
    ANC = "ANC"
    PC = "PC"
    PNC = "PNC"
    PATRIMONIO = "PATRIMONIO"
    EXCLUIDA_CORRECTORA = "EXCLUIDA_CORRECTORA"
    SIN_GRUPO = "SIN_GRUPO"


class CuentaPCGE(BaseModel):
    """Representa una cuenta contable de dos dígitos del PCGE."""

    codigo: str
    nombre: str
    elemento: int
    naturaleza: NaturalezaCuenta
    grupo_ratio: GrupoRatio
    es_correctora: bool = False
    permite_cuenta_t: bool = True


class CatalogoPCGE:
    """Repositorio de consulta y validación del catálogo PCGE permitido."""

    def __init__(self, ruta_catalogo: Path | None = None) -> None:
        ruta = ruta_catalogo or RUTA_CATALOGO_PCGE
        with ruta.open("r", encoding="utf-8") as archivo:
            registros = json.load(archivo)
        self._cuentas: dict[str, CuentaPCGE] = {
            item["codigo"]: CuentaPCGE(**item) for item in registros
        }

    @staticmethod
    def es_elemento_7_prohibido(codigo: str) -> bool:
        """Indica si el código corresponde a una cuenta prohibida del elemento 7 (71-79)."""
        limpio = codigo.strip()
        return len(limpio) == 2 and limpio.isdigit() and limpio.startswith("7") and limpio != "70"

    def obtener(self, codigo: str) -> CuentaPCGE:
        """Retorna la cuenta PCGE si es válida (2 dígitos, elementos 1-6 o 70)."""
        if not isinstance(codigo, str):
            raise CuentaInvalidaError(f"El código de cuenta debe ser texto, se recibió: {codigo!r}")
        limpio = codigo.strip()
        if len(limpio) != 2 or not limpio.isdigit():
            raise CuentaInvalidaError(
                f"Solo se permiten cuentas PCGE de 2 dígitos (sin subcuentas): {codigo!r}"
            )
        if limpio[0] in {"8", "9", "0"}:
            raise CuentaInvalidaError(
                f"Cuenta '{limpio}' prohibida: no se permiten elementos 8, 9 ni 0."
            )
        if self.es_elemento_7_prohibido(limpio):
            raise CuentaInvalidaError(
                f"Cuenta '{limpio}' prohibida: del elemento 7 solo se permite la cuenta 70."
            )
        cuenta = self._cuentas.get(limpio)
        if cuenta is None:
            raise CuentaInvalidaError(f"La cuenta '{limpio}' no existe en el catálogo PCGE.")
        return cuenta

    def validar_para_asiento(self, codigo: str, *, permitir_59_reserva: bool = False) -> CuentaPCGE:
        """Valida que la cuenta pueda utilizarse en asientos y cuentas T (salvo 59 en reserva 59/58)."""
        cuenta = self.obtener(codigo)
        if not cuenta.permite_cuenta_t and not (permitir_59_reserva and cuenta.codigo == "59"):
            raise CuentaInvalidaError(
                f"La cuenta '{cuenta.codigo}' ({cuenta.nombre}) solo aparece en balances; "
                "nunca se registra en asientos ni en cuentas T."
            )
        return cuenta

    def validar_para_saldo_inicial(self, codigo: str) -> CuentaPCGE:
        """Valida cuentas permitidas en saldos iniciales (elementos 1 al 5, incluida la 59)."""
        cuenta = self.obtener(codigo)
        if cuenta.elemento in {6, 7}:
            raise CuentaInvalidaError(
                f"La cuenta '{cuenta.codigo}' es de resultados y no puede figurar en saldos iniciales."
            )
        return cuenta

    def lado_esperado_saldo_inicial(self, codigo: str) -> LadoContable:
        """Determina si el saldo inicial va al DEBE o al HABER según naturaleza y correctoras."""
        cuenta = self.validar_para_saldo_inicial(codigo)
        if cuenta.elemento in {1, 2, 3} and not cuenta.es_correctora:
            return LadoContable.DEBE
        return LadoContable.HABER

    def listar_cuentas(self) -> list[CuentaPCGE]:
        """Devuelve todas las cuentas del catálogo ordenadas por código."""
        return [self._cuentas[c] for c in sorted(self._cuentas)]


@lru_cache(maxsize=1)
def obtener_catalogo() -> CatalogoPCGE:
    """Devuelve la instancia única cacheada del catálogo PCGE."""
    return CatalogoPCGE()
