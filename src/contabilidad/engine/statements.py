"""Estados Financieros: Balance Inicial, EGP y Balance Final (incorporando 59 + utilidad)."""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal

from pydantic import BaseModel, Field

from contabilidad.config import CUENTA_COSTO_VENTAS, CUENTA_RESULTADOS_ACUMULADOS
from contabilidad.domain.exceptions import PartidaDobleError
from contabilidad.domain.models import CasoContable, CategoriaSupuesto, Supuesto
from contabilidad.domain.pcge import LadoContable, obtener_catalogo
from contabilidad.engine.ledger import LibroMayor


class LineaEstadoFinanciero(BaseModel):
    """Partida individual presentada en un Balance o Estado de Ganancias y Pérdidas."""

    cuenta_codigo: str
    cuenta_nombre: str
    monto: Decimal
    nota: str = ""


class BalanceGeneral(BaseModel):
    """Balance Inicial o Balance Final con verificación estricta Activo = Pasivo + Patrimonio."""

    titulo: str
    activos: list[LineaEstadoFinanciero] = Field(default_factory=list)
    pasivos: list[LineaEstadoFinanciero] = Field(default_factory=list)
    patrimonio: list[LineaEstadoFinanciero] = Field(default_factory=list)
    total_activo: Decimal = Decimal("0.00")
    total_pasivo: Decimal = Decimal("0.00")
    total_patrimonio: Decimal = Decimal("0.00")
    esta_cuadrado: bool = False


class EstadoGananciasPerdidas(BaseModel):
    """EGP construido desde los saldos finales sin cierre de las cuentas 70 y elemento 6."""

    ingresos: list[LineaEstadoFinanciero] = Field(default_factory=list)
    gastos: list[LineaEstadoFinanciero] = Field(default_factory=list)
    total_ingresos: Decimal = Decimal("0.00")
    costo_ventas: Decimal = Decimal("0.00")
    utilidad_bruta: Decimal = Decimal("0.00")
    gastos_financieros: Decimal = Decimal("0.00")
    total_gastos: Decimal = Decimal("0.00")
    utilidad_del_ejercicio: Decimal = Decimal("0.00")


def construir_balance_inicial(caso: CasoContable) -> BalanceGeneral:
    """Arma el Balance Inicial directamente desde saldos_iniciales (sin asiento de apertura)."""
    catalogo = obtener_catalogo()
    agrupado: dict[str, Decimal] = defaultdict(Decimal)
    for saldo in caso.saldos_iniciales:
        signo = Decimal("1") if saldo.lado == LadoContable.DEBE else Decimal("-1")
        agrupado[saldo.cuenta_codigo] += signo * saldo.monto

    activos: list[LineaEstadoFinanciero] = []
    pasivos: list[LineaEstadoFinanciero] = []
    patrimonio: list[LineaEstadoFinanciero] = []

    for codigo in sorted(agrupado):
        neto_deudor = agrupado[codigo]
        if neto_deudor == Decimal("0.00"):
            continue
        cuenta = catalogo.obtener(codigo)
        if cuenta.es_correctora:
            activos.append(
                LineaEstadoFinanciero(
                    cuenta_codigo=codigo,
                    cuenta_nombre=cuenta.nombre,
                    monto=neto_deudor,  # negativo, resta al activo
                    nota="Cuenta correctora (disminuye el Activo)",
                )
            )
        elif cuenta.elemento in {1, 2, 3}:
            activos.append(
                LineaEstadoFinanciero(
                    cuenta_codigo=codigo,
                    cuenta_nombre=cuenta.nombre,
                    monto=neto_deudor,
                )
            )
        elif cuenta.elemento == 4:
            pasivos.append(
                LineaEstadoFinanciero(
                    cuenta_codigo=codigo,
                    cuenta_nombre=cuenta.nombre,
                    monto=-neto_deudor,
                )
            )
        elif cuenta.elemento == 5:
            patrimonio.append(
                LineaEstadoFinanciero(
                    cuenta_codigo=codigo,
                    cuenta_nombre=cuenta.nombre,
                    monto=-neto_deudor,
                )
            )

    total_activo = sum((l.monto for l in activos), Decimal("0.00"))
    total_pasivo = sum((l.monto for l in pasivos), Decimal("0.00"))
    total_patrimonio = sum((l.monto for l in patrimonio), Decimal("0.00"))
    cuadrado = total_activo == (total_pasivo + total_patrimonio)
    if not cuadrado:
        raise PartidaDobleError(
            f"El Balance Inicial no cuadra: Activo ({total_activo}) != "
            f"Pasivo + Patrimonio ({total_pasivo + total_patrimonio})."
        )

    return BalanceGeneral(
        titulo="Balance Inicial",
        activos=activos,
        pasivos=pasivos,
        patrimonio=patrimonio,
        total_activo=total_activo,
        total_pasivo=total_pasivo,
        total_patrimonio=total_patrimonio,
        esta_cuadrado=True,
    )


def construir_egp(mayor: LibroMayor) -> EstadoGananciasPerdidas:
    """Arma el Estado de Ganancias y Pérdidas desde los saldos finales del Libro Mayor."""
    catalogo = obtener_catalogo()
    ingresos: list[LineaEstadoFinanciero] = []
    gastos: list[LineaEstadoFinanciero] = []

    for cuenta_t in mayor.cuentas_t:
        cuenta = catalogo.obtener(cuenta_t.cuenta_codigo)
        if cuenta.elemento == 7:
            saldo = cuenta_t.total_haber - cuenta_t.total_debe
            if saldo != Decimal("0.00"):
                ingresos.append(
                    LineaEstadoFinanciero(
                        cuenta_codigo=cuenta.codigo,
                        cuenta_nombre=cuenta.nombre,
                        monto=saldo,
                    )
                )
        elif cuenta.elemento == 6:
            saldo = cuenta_t.total_debe - cuenta_t.total_haber
            if saldo != Decimal("0.00"):
                gastos.append(
                    LineaEstadoFinanciero(
                        cuenta_codigo=cuenta.codigo,
                        cuenta_nombre=cuenta.nombre,
                        monto=saldo,
                    )
                )

    total_ingresos = sum((l.monto for l in ingresos), Decimal("0.00"))
    costo_ventas = sum(
        (l.monto for l in gastos if l.cuenta_codigo == CUENTA_COSTO_VENTAS),
        Decimal("0.00"),
    )
    gastos_financieros = sum(
        (l.monto for l in gastos if l.cuenta_codigo == "67"),
        Decimal("0.00"),
    )
    total_gastos = sum((l.monto for l in gastos), Decimal("0.00"))

    return EstadoGananciasPerdidas(
        ingresos=ingresos,
        gastos=gastos,
        total_ingresos=total_ingresos,
        costo_ventas=costo_ventas,
        utilidad_bruta=total_ingresos - costo_ventas,
        gastos_financieros=gastos_financieros,
        total_gastos=total_gastos,
        utilidad_del_ejercicio=total_ingresos - total_gastos,
    )


def construir_balance_final(
    caso: CasoContable,
    mayor: LibroMayor,
    egp: EstadoGananciasPerdidas,
    *,
    supuestos_extra: list[Supuesto] | None = None,
) -> BalanceGeneral:
    """Arma el Balance Final incorporando 59 = SI(59) + utilidad y verificando A = P + Pt."""
    catalogo = obtener_catalogo()
    activos: list[LineaEstadoFinanciero] = []
    pasivos: list[LineaEstadoFinanciero] = []
    patrimonio: list[LineaEstadoFinanciero] = []

    for cuenta_t in mayor.cuentas_t:
        cuenta = catalogo.obtener(cuenta_t.cuenta_codigo)
        if cuenta.elemento not in {1, 2, 3, 4, 5}:
            continue
        neto_deudor = cuenta_t.total_debe - cuenta_t.total_haber
        if neto_deudor == Decimal("0.00"):
            continue

        if cuenta.es_correctora:
            activos.append(
                LineaEstadoFinanciero(
                    cuenta_codigo=cuenta.codigo,
                    cuenta_nombre=cuenta.nombre,
                    monto=neto_deudor,  # negativo cuando tiene saldo acreedor
                    nota="Cuenta correctora (disminuye el Activo)",
                )
            )
        elif cuenta.elemento in {1, 2, 3}:
            if neto_deudor > Decimal("0.00"):
                activos.append(
                    LineaEstadoFinanciero(
                        cuenta_codigo=cuenta.codigo,
                        cuenta_nombre=cuenta.nombre,
                        monto=neto_deudor,
                    )
                )
            else:
                pasivos.append(
                    LineaEstadoFinanciero(
                        cuenta_codigo=cuenta.codigo,
                        cuenta_nombre=cuenta.nombre,
                        monto=-neto_deudor,
                        nota="Saldo acreedor reclasificado en presentación",
                    )
                )
        elif cuenta.elemento == 4:
            if neto_deudor < Decimal("0.00"):
                pasivos.append(
                    LineaEstadoFinanciero(
                        cuenta_codigo=cuenta.codigo,
                        cuenta_nombre=cuenta.nombre,
                        monto=-neto_deudor,
                    )
                )
            else:
                nota_deudor = "Saldo deudor (crédito fiscal a favor)"
                activos.append(
                    LineaEstadoFinanciero(
                        cuenta_codigo=cuenta.codigo,
                        cuenta_nombre=cuenta.nombre,
                        monto=neto_deudor,
                        nota=nota_deudor,
                    )
                )
                if supuestos_extra is not None:
                    supuestos_extra.append(
                        Supuesto(
                            categoria=CategoriaSupuesto.ELECCION_CUENTA,
                            referencia=cuenta.codigo,
                            descripcion=(
                                f"La cuenta {cuenta.codigo} ({cuenta.nombre}) cerró con saldo "
                                f"deudor de S/ {neto_deudor:.2f}; se presenta en el Activo del Balance Final."
                            ),
                        )
                    )
        elif cuenta.elemento == 5:
            patrimonio.append(
                LineaEstadoFinanciero(
                    cuenta_codigo=cuenta.codigo,
                    cuenta_nombre=cuenta.nombre,
                    monto=-neto_deudor,
                )
            )

    # Incorporación de la cuenta 59 (nunca tiene cuenta T; se calcula desde SI + movimientos 59 + EGP)
    si_59 = sum(
        (s.monto for s in caso.saldos_iniciales if s.cuenta_codigo == CUENTA_RESULTADOS_ACUMULADOS),
        Decimal("0.00"),
    )
    debe_59 = sum(
        (
            l.debe
            for a in caso.asientos
            for l in a.lineas
            if l.cuenta_codigo == CUENTA_RESULTADOS_ACUMULADOS
        ),
        Decimal("0.00"),
    )
    haber_59 = sum(
        (
            l.haber
            for a in caso.asientos
            for l in a.lineas
            if l.cuenta_codigo == CUENTA_RESULTADOS_ACUMULADOS
        ),
        Decimal("0.00"),
    )
    saldo_59 = si_59 + haber_59 - debe_59 + egp.utilidad_del_ejercicio
    if (
        si_59 != Decimal("0.00")
        or debe_59 != Decimal("0.00")
        or haber_59 != Decimal("0.00")
        or egp.utilidad_del_ejercicio != Decimal("0.00")
    ):
        cuenta_59 = catalogo.obtener(CUENTA_RESULTADOS_ACUMULADOS)
        if debe_59 == Decimal("0.00") and haber_59 == Decimal("0.00"):
            nota_59 = (
                f"SI 59 (S/ {si_59:.2f}) + Resultado del ejercicio (S/ {egp.utilidad_del_ejercicio:.2f})"
            )
        else:
            partes = [f"{si_59:,.2f}"]
            if haber_59 > Decimal("0.00"):
                partes.append(f"+ {haber_59:,.2f}")
            if debe_59 > Decimal("0.00"):
                partes.append(f"− {debe_59:,.2f}")
            if egp.utilidad_del_ejercicio >= Decimal("0.00"):
                partes.append(f"+ {egp.utilidad_del_ejercicio:,.2f}")
            else:
                partes.append(f"− {abs(egp.utilidad_del_ejercicio):,.2f}")
            nota_59 = " ".join(partes)
        patrimonio.append(
            LineaEstadoFinanciero(
                cuenta_codigo=cuenta_59.codigo,
                cuenta_nombre=cuenta_59.nombre,
                monto=saldo_59,
                nota=nota_59,
            )
        )

    patrimonio.sort(key=lambda x: x.cuenta_codigo)

    total_activo = sum((l.monto for l in activos), Decimal("0.00"))
    total_pasivo = sum((l.monto for l in pasivos), Decimal("0.00"))
    total_patrimonio = sum((l.monto for l in patrimonio), Decimal("0.00"))
    cuadrado = total_activo == (total_pasivo + total_patrimonio)
    if not cuadrado:
        raise PartidaDobleError(
            f"El Balance Final no cuadra: Activo ({total_activo}) != "
            f"Pasivo ({total_pasivo}) + Patrimonio ({total_patrimonio})."
        )

    return BalanceGeneral(
        titulo="Balance Final",
        activos=activos,
        pasivos=pasivos,
        patrimonio=patrimonio,
        total_activo=total_activo,
        total_pasivo=total_pasivo,
        total_patrimonio=total_patrimonio,
        esta_cuadrado=True,
    )
