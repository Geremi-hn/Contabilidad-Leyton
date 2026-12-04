"""Motor de Cuentas T en vivo (Libro Mayor parcial/completo sin cuenta 59)."""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from typing import Sequence

from pydantic import BaseModel, Field

from contabilidad.domain.models import Asiento, LineaAsiento, SaldoInicial
from contabilidad.domain.pcge import LadoContable, obtener_catalogo


class MovimientoCuentaT(BaseModel):
    """Representa una anotación individual al Debe o al Haber de una cuenta T."""

    referencia: str
    monto: Decimal
    es_borrador: bool = False
    glosa: str = ""


class CuentaT(BaseModel):
    """Estructura completa de una Cuenta T con sus movimientos y saldo final."""

    cuenta_codigo: str
    cuenta_nombre: str
    debe: list[MovimientoCuentaT] = Field(default_factory=list)
    haber: list[MovimientoCuentaT] = Field(default_factory=list)
    total_debe: Decimal = Decimal("0.00")
    total_haber: Decimal = Decimal("0.00")
    saldo_final: Decimal = Decimal("0.00")
    lado_saldo: str = "SALDADO"


def construir_cuentas_t(
    saldos_iniciales: Sequence[SaldoInicial],
    asientos_confirmados: Sequence[Asiento],
    *,
    lineas_borrador: Sequence[LineaAsiento] | None = None,
    referencia_borrador: str | None = None,
) -> list[CuentaT]:
    """Construye las Cuentas T ordenadas por código omitiendo estrictamente la cuenta 59."""
    catalogo = obtener_catalogo()
    movs_debe: dict[str, list[MovimientoCuentaT]] = defaultdict(list)
    movs_haber: dict[str, list[MovimientoCuentaT]] = defaultdict(list)
    nombres: dict[str, str] = {}

    def _registrar_cuenta(codigo: str) -> bool:
        cuenta = catalogo.obtener(codigo)
        if not cuenta.permite_cuenta_t:
            return False
        nombres[cuenta.codigo] = cuenta.nombre
        return True

    # 1. Saldos iniciales (SI con su letra, sin asiento de apertura)
    for saldo in saldos_iniciales:
        if not _registrar_cuenta(saldo.cuenta_codigo):
            continue
        mov = MovimientoCuentaT(
            referencia=f"SI ({saldo.letra})",
            monto=saldo.monto,
            es_borrador=False,
            glosa=saldo.descripcion,
        )
        if saldo.lado == LadoContable.DEBE:
            movs_debe[saldo.cuenta_codigo].append(mov)
        else:
            movs_haber[saldo.cuenta_codigo].append(mov)

    # 2. Asientos confirmados
    for asiento in asientos_confirmados:
        for linea in asiento.lineas:
            if not _registrar_cuenta(linea.cuenta_codigo):
                continue
            if linea.debe > Decimal("0.00"):
                movs_debe[linea.cuenta_codigo].append(
                    MovimientoCuentaT(
                        referencia=asiento.referencia,
                        monto=linea.debe,
                        glosa=asiento.glosa,
                    )
                )
            if linea.haber > Decimal("0.00"):
                movs_haber[linea.cuenta_codigo].append(
                    MovimientoCuentaT(
                        referencia=asiento.referencia,
                        monto=linea.haber,
                        glosa=asiento.glosa,
                    )
                )

    # 3. Líneas borrador en vivo de la operación en revisión
    if lineas_borrador:
        ref_borrador = f"{referencia_borrador or 'Borrador'} *"
        for linea in lineas_borrador:
            if not _registrar_cuenta(linea.cuenta_codigo):
                continue
            if linea.debe > Decimal("0.00"):
                movs_debe[linea.cuenta_codigo].append(
                    MovimientoCuentaT(
                        referencia=ref_borrador,
                        monto=linea.debe,
                        es_borrador=True,
                        glosa=linea.explicacion_monto,
                    )
                )
            if linea.haber > Decimal("0.00"):
                movs_haber[linea.cuenta_codigo].append(
                    MovimientoCuentaT(
                        referencia=ref_borrador,
                        monto=linea.haber,
                        es_borrador=True,
                        glosa=linea.explicacion_monto,
                    )
                )

    cuentas_t: list[CuentaT] = []
    for codigo in sorted(nombres):
        lista_d = movs_debe[codigo]
        lista_h = movs_haber[codigo]
        total_d = sum((m.monto for m in lista_d), Decimal("0.00"))
        total_h = sum((m.monto for m in lista_h), Decimal("0.00"))
        if total_d > total_h:
            saldo_final = total_d - total_h
            lado_saldo = "DEUDOR"
        elif total_h > total_d:
            saldo_final = total_h - total_d
            lado_saldo = "ACREEDOR"
        else:
            saldo_final = Decimal("0.00")
            lado_saldo = "SALDADO"

        cuentas_t.append(
            CuentaT(
                cuenta_codigo=codigo,
                cuenta_nombre=nombres[codigo],
                debe=lista_d,
                haber=lista_h,
                total_debe=total_d,
                total_haber=total_h,
                saldo_final=saldo_final,
                lado_saldo=lado_saldo,
            )
        )
    return cuentas_t
