"""Filas de equivalente en moneda extranjera para los exportadores (Excel y PDF).

Todos los importes se convierten con ``convertir_desde_pen``; los motores siguen trabajando en soles.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from contabilidad.domain.moneda import TipoCambio, convertir_desde_pen, texto_tipo_cambio
from contabilidad.engine.assumptions import PaqueteEstadosFinancieros


@dataclass(frozen=True)
class FilaEquivalente:
    etiqueta: str
    monto_pen: Decimal
    equivalente: Decimal
    es_total: bool = False


@dataclass(frozen=True)
class SeccionEquivalente:
    titulo: str
    filas: tuple[FilaEquivalente, ...]


def nota_tipo_cambio(tc: TipoCambio) -> str:
    return f"Tipo de cambio: {texto_tipo_cambio(tc)}. Equivalente = importe en S/ dividido entre la tasa."


def secciones_equivalentes(paquete: PaqueteEstadosFinancieros, tc: TipoCambio) -> list[SeccionEquivalente]:
    def f(etiqueta: str, monto: Decimal, total: bool = False) -> FilaEquivalente:
        return FilaEquivalente(etiqueta, monto, convertir_desde_pen(monto, tc.tasa), total)

    bf = paquete.balance_final
    balance = [f(f"{l.cuenta_codigo} {l.cuenta_nombre}", l.monto) for l in bf.activos]
    balance.append(f("Total activo", bf.total_activo, True))
    balance += [f(f"{l.cuenta_codigo} {l.cuenta_nombre}", l.monto) for l in bf.pasivos]
    balance.append(f("Total pasivo", bf.total_pasivo, True))
    balance += [f(f"{l.cuenta_codigo} {l.cuenta_nombre}", l.monto) for l in bf.patrimonio]
    balance.append(f("Total patrimonio", bf.total_patrimonio, True))
    balance.append(f("Total pasivo y patrimonio", bf.total_pasivo + bf.total_patrimonio, True))

    egp = paquete.egp
    res = [f(f"{l.cuenta_codigo} {l.cuenta_nombre}", l.monto) for l in egp.ingresos]
    res.append(f("Total ingresos", egp.total_ingresos, True))
    res += [f(f"{l.cuenta_codigo} {l.cuenta_nombre}", l.monto) for l in egp.gastos]
    res.append(f("Total gastos", egp.total_gastos, True))
    res.append(f("Resultado del ejercicio", egp.utilidad_del_ejercicio, True))

    fe = paquete.flujo_efectivo
    flujo = [
        f("Saldo inicial de caja", fe.saldo_inicial),
        f("Saldo de caja de operación", fe.operacion.saldo),
        f("Saldo de caja de inversión", fe.inversion.saldo),
        f("Saldo de caja de financiamiento", fe.financiamiento.saldo),
        f("Saldo de caja final", fe.saldo_final, True),
    ]
    return [
        SeccionEquivalente("Balance final", tuple(balance)),
        SeccionEquivalente("Estado de Ganancias y Pérdidas", tuple(res)),
        SeccionEquivalente("Estado de Flujo de Efectivo", tuple(flujo)),
    ]
