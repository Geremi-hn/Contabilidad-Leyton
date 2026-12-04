"""Libro Mayor con validación estricta de referencias ①…ⓝ y exclusión de cuenta 59."""

from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, Field

from contabilidad.domain.exceptions import ConteoOperacionesError, CuentaInvalidaError
from contabilidad.domain.models import CasoContable
from contabilidad.domain.referencias import circulo_a_numero, es_referencia_circulo
from contabilidad.engine.t_accounts import CuentaT, construir_cuentas_t


class LibroMayor(BaseModel):
    """Libro mayor completo construido desde saldos iniciales y asientos confirmados."""

    cuentas_t: list[CuentaT] = Field(default_factory=list)
    referencias_esperadas: list[str] = Field(default_factory=list)
    referencias_encontradas: list[str] = Field(default_factory=list)
    referencias_completas: bool = False
    tiene_cv_independiente: bool = False

    def obtener_cuenta(self, codigo: str) -> CuentaT | None:
        """Devuelve la Cuenta T del código solicitado o None si no tuvo movimiento."""
        for cuenta in self.cuentas_t:
            if cuenta.cuenta_codigo == codigo:
                return cuenta
        return None

    def saldo_neto_deudor(self, codigo: str) -> Decimal:
        """Retorna (Debe - Haber) de la cuenta; positivo si deudor, negativo si acreedor."""
        cuenta = self.obtener_cuenta(codigo)
        if cuenta is None:
            return Decimal("0.00")
        return cuenta.total_debe - cuenta.total_haber

    def saldo_neto_acreedor(self, codigo: str) -> Decimal:
        """Retorna (Haber - Debe) de la cuenta; positivo si acreedor, negativo si deudor."""
        cuenta = self.obtener_cuenta(codigo)
        if cuenta is None:
            return Decimal("0.00")
        return cuenta.total_haber - cuenta.total_debe


def construir_libro_mayor(caso: CasoContable) -> LibroMayor:
    """Construye el Libro Mayor validando M = N - E, referencias completas y ausencia de 59."""
    caso.validar_integridad()
    cuentas_t = construir_cuentas_t(caso.saldos_iniciales, caso.asientos)

    if any(c.cuenta_codigo == "59" for c in cuentas_t):
        raise CuentaInvalidaError(
            "La cuenta 59 no puede aparecer nunca en el Libro Mayor (Cuentas T)."
        )

    esperadas = [op.simbolo_ref for op in caso.operaciones_activas]
    excluidas_set = {op.simbolo_ref for op in caso.excluidas}
    refs_op_encontradas: set[str] = set()
    tiene_cv = False

    for cuenta in cuentas_t:
        for mov in cuenta.debe + cuenta.haber:
            ref = mov.referencia
            if ref.startswith("SI ("):
                continue
            if ref == "CV":
                tiene_cv = True
                continue
            if ref in excluidas_set:
                raise ConteoOperacionesError(
                    f"La referencia excluida {ref} apareció en la cuenta T {cuenta.cuenta_codigo}."
                )
            if not es_referencia_circulo(ref):
                raise ConteoOperacionesError(
                    f"Referencia no permitida en el Libro Mayor: '{ref}'."
                )
            refs_op_encontradas.add(ref)

    ordenadas = sorted(refs_op_encontradas, key=circulo_a_numero)
    if set(ordenadas) != set(esperadas):
        faltantes = sorted(set(esperadas) - set(ordenadas), key=circulo_a_numero)
        sobrantes = sorted(set(ordenadas) - set(esperadas), key=circulo_a_numero)
        raise ConteoOperacionesError(
            f"Las referencias del Libro Mayor no están completas. "
            f"Faltantes={faltantes}, sobrantes={sobrantes}."
        )

    return LibroMayor(
        cuentas_t=cuentas_t,
        referencias_esperadas=esperadas,
        referencias_encontradas=ordenadas,
        referencias_completas=True,
        tiene_cv_independiente=tiene_cv,
    )
