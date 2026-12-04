"""Motor contable base: IGV, mercaderías combinadas, ventas con CV, saldos iniciales."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from contabilidad.config import (
    CUENTA_CAPITAL,
    CUENTA_CLIENTES,
    CUENTA_COMPRAS,
    CUENTA_COSTO_VENTAS,
    CUENTA_EFECTIVO,
    CUENTA_IGV,
    CUENTA_MERCADERIAS,
    CUENTA_PROVEEDORES,
    CUENTA_VARIACION_INVENTARIOS,
    CUENTA_VENTAS,
    PRECISION_MONEDA,
    TASA_IGV,
)
from contabilidad.domain.exceptions import CuentaInvalidaError, ReglaContableError
from contabilidad.domain.models import (
    ActividadFlujo,
    Asiento,
    CategoriaSupuesto,
    LineaAsiento,
    SaldoInicial,
    Supuesto,
    TipoAsiento,
)
from contabilidad.domain.pcge import CatalogoPCGE, LadoContable, obtener_catalogo
from contabilidad.domain.referencias import letra_saldo_inicial, numero_a_circulo
from contabilidad.domain.validators import validar_equilibrio_saldos_iniciales

MontoEntrada = Decimal | int | str


def redondear_moneda(valor: MontoEntrada) -> Decimal:
    """Convierte a Decimal y redondea a 2 decimales con ROUND_HALF_UP."""
    return Decimal(str(valor)).quantize(PRECISION_MONEDA, rounding=ROUND_HALF_UP)


def calcular_igv(base: MontoEntrada, tasa: Decimal = TASA_IGV) -> Decimal:
    """Calcula el IGV (18% por defecto) a partir de una base imponible."""
    base_d = redondear_moneda(base)
    if base_d < Decimal("0.00"):
        raise ReglaContableError("La base imponible no puede ser negativa.")
    return redondear_moneda(base_d * tasa)


def desglosar_con_igv(
    total_con_igv: MontoEntrada,
    tasa: Decimal = TASA_IGV,
) -> tuple[Decimal, Decimal]:
    """Separa base e IGV de un total con IGV incluido garantizando base + igv == total."""
    total_d = redondear_moneda(total_con_igv)
    if total_d <= Decimal("0.00"):
        raise ReglaContableError("El monto total con IGV debe ser mayor que cero.")
    base_d = redondear_moneda(total_d / (Decimal("1.00") + tasa))
    igv_d = total_d - base_d
    return base_d, igv_d


def _resolver_base_e_igv(
    monto: MontoEntrada,
    incluye_igv: bool,
    aplicar_igv: bool,
    tasa: Decimal = TASA_IGV,
) -> tuple[Decimal, Decimal, Decimal]:
    """Devuelve (base, igv, total) validando que el monto sea positivo."""
    monto_d = redondear_moneda(monto)
    if monto_d <= Decimal("0.00"):
        raise ReglaContableError("El monto de la operación debe ser mayor que cero.")
    if not aplicar_igv:
        return monto_d, Decimal("0.00"), monto_d
    if incluye_igv:
        base_d, igv_d = desglosar_con_igv(monto_d, tasa=tasa)
        return base_d, igv_d, monto_d
    igv_d = calcular_igv(monto_d, tasa=tasa)
    return monto_d, igv_d, monto_d + igv_d


def normalizar_o_validar_cuenta_ingreso(
    codigo: str,
    referencia: str,
    supuestos: list[Supuesto] | None = None,
    redirigir_elemento_7: bool = True,
) -> str:
    """Garantiza regla 4: del elemento 7 solo se usa la cuenta 70 (Ventas)."""
    limpio = codigo.strip()
    if CatalogoPCGE.es_elemento_7_prohibido(limpio) and redirigir_elemento_7:
        if supuestos is not None:
            supuestos.append(
                Supuesto(
                    categoria=CategoriaSupuesto.CUENTA_70,
                    referencia=referencia,
                    descripcion=(
                        f"La operación {referencia} sugería la cuenta {limpio}, pero por la "
                        "regla del elemento 7 se llevó únicamente a la cuenta 70 (Ventas)."
                    ),
                )
            )
        return CUENTA_VENTAS
    obtener_catalogo().validar_para_asiento(limpio)
    return limpio


def _construir_lineas_pago_o_cobro(
    *,
    total: Decimal,
    lado: LadoContable,
    cuenta_credito: str,
    es_credito: bool,
    porcentaje_efectivo: MontoEntrada | None,
    efectivo_explicito: bool,
    referencia: str,
    tipo_operacion: str,
    actividad_flujo: ActividadFlujo,
    supuestos: list[Supuesto] | None,
    explicacion_total: str,
) -> list[LineaAsiento]:
    """Genera las líneas de efectivo (10) y/o crédito respetando la regla 4B."""
    lineas: list[LineaAsiento] = []

    def _crear_linea(codigo: str, monto: Decimal, explicacion: str, flujo: ActividadFlujo) -> LineaAsiento:
        if lado == LadoContable.DEBE:
            return LineaAsiento(
                cuenta_codigo=codigo,
                debe=monto,
                explicacion_monto=explicacion,
                actividad_flujo=flujo,
            )
        return LineaAsiento(
            cuenta_codigo=codigo,
            haber=monto,
            explicacion_monto=explicacion,
            actividad_flujo=flujo,
        )

    if porcentaje_efectivo is not None:
        pct = Decimal(str(porcentaje_efectivo))
        if pct < Decimal("0") or pct > Decimal("100"):
            raise ReglaContableError("El porcentaje en efectivo debe estar entre 0 y 100.")
        if pct == Decimal("100"):
            lineas.append(
                _crear_linea(
                    CUENTA_EFECTIVO,
                    total,
                    f"100% al contado sobre {explicacion_total}",
                    actividad_flujo,
                )
            )
        elif pct == Decimal("0"):
            lineas.append(
                _crear_linea(
                    cuenta_credito,
                    total,
                    f"100% al crédito sobre {explicacion_total}",
                    ActividadFlujo.NO_APLICA,
                )
            )
        else:
            monto_ef = redondear_moneda(total * pct / Decimal("100"))
            monto_cred = total - monto_ef
            pct_cred = Decimal("100") - pct
            if monto_ef > Decimal("0.00"):
                lineas.append(
                    _crear_linea(
                        CUENTA_EFECTIVO,
                        monto_ef,
                        f"{pct}% en efectivo de {total} ({explicacion_total})",
                        actividad_flujo,
                    )
                )
            if monto_cred > Decimal("0.00"):
                lineas.append(
                    _crear_linea(
                        cuenta_credito,
                        monto_cred,
                        f"{pct_cred}% al crédito de {total} ({explicacion_total})",
                        ActividadFlujo.NO_APLICA,
                    )
                )
        return lineas

    if es_credito:
        lineas.append(
            _crear_linea(
                cuenta_credito,
                total,
                f"Al crédito por {explicacion_total}",
                ActividadFlujo.NO_APLICA,
            )
        )
        return lineas

    # Efectivo por defecto (regla 4B)
    if not efectivo_explicito and supuestos is not None:
        supuestos.append(
            Supuesto(
                categoria=CategoriaSupuesto.EFECTIVO_DEFAULT,
                referencia=referencia,
                descripcion=(
                    f"La {tipo_operacion} {referencia} no indica crédito expreso; "
                    "se asume en efectivo (cuenta 10) según la regla 4B."
                ),
            )
        )
    lineas.append(
        _crear_linea(
            CUENTA_EFECTIVO,
            total,
            f"Cobro/pago en efectivo ({explicacion_total})",
            actividad_flujo,
        )
    )
    return lineas


def construir_saldos_iniciales(
    items: list[dict[str, Any]],
    *,
    despejar_capital: bool = False,
    cuenta_despeje: str = CUENTA_CAPITAL,
    descripcion_despeje: str = "Capital social (despejado)",
    supuestos: list[Supuesto] | None = None,
) -> list[SaldoInicial]:
    """Construye y valida saldos iniciales con letras A, B, C... sin asiento de apertura."""
    catalogo = obtener_catalogo()
    saldos: list[SaldoInicial] = []
    letras_usadas: set[str] = {
        str(item["letra"]).strip().upper()
        for item in items
        if item.get("letra")
    }
    indice_letra = 0

    def _siguiente_letra() -> str:
        nonlocal indice_letra
        while True:
            candidata = letra_saldo_inicial(indice_letra)
            indice_letra += 1
            if candidata not in letras_usadas:
                letras_usadas.add(candidata)
                return candidata

    for item in items:
        codigo = str(item["cuenta_codigo"]).strip()
        lado = item.get("lado")
        if lado is None:
            lado = catalogo.lado_esperado_saldo_inicial(codigo)
        elif isinstance(lado, str):
            lado = LadoContable(lado.strip().upper())

        letra = str(item["letra"]).strip().upper() if item.get("letra") else _siguiente_letra()
        saldos.append(
            SaldoInicial(
                letra=letra,
                descripcion=str(item["descripcion"]),
                cuenta_codigo=codigo,
                monto=item["monto"],
                lado=lado,
                explicacion=str(item.get("explicacion", "Dato directo del balance inicial")),
                es_despejado=bool(item.get("es_despejado", False)),
            )
        )

    if despejar_capital:
        total_debe = sum((s.monto for s in saldos if s.lado == LadoContable.DEBE), Decimal("0.00"))
        total_haber = sum((s.monto for s in saldos if s.lado == LadoContable.HABER), Decimal("0.00"))
        diferencia = total_debe - total_haber
        if diferencia <= Decimal("0.00"):
            raise ReglaContableError(
                f"No se puede despejar capital positivo: Activo ({total_debe}) <= "
                f"Pasivo/Otros ({total_haber})."
            )
        letra_despeje = _siguiente_letra()
        explicacion = (
            f"Despeje: Activo ({total_debe}) - Pasivo y correctoras ({total_haber}) = {diferencia}"
        )
        saldos.append(
            SaldoInicial(
                letra=letra_despeje,
                descripcion=descripcion_despeje,
                cuenta_codigo=cuenta_despeje,
                monto=diferencia,
                lado=LadoContable.HABER,
                explicacion=explicacion,
                es_despejado=True,
            )
        )
        if supuestos is not None:
            supuestos.append(
                Supuesto(
                    categoria=CategoriaSupuesto.DESPEJE_CAPITAL,
                    referencia=letra_despeje,
                    descripcion=(
                        f"Se despejó la cuenta {cuenta_despeje} ({letra_despeje}) "
                        f"por S/ {diferencia}: {explicacion}."
                    ),
                )
            )

    validar_equilibrio_saldos_iniciales(saldos)
    return saldos


def crear_asiento_compra_mercaderias(
    *,
    numero_operacion: int,
    monto: MontoEntrada,
    glosa: str = "Por la compra de mercaderías",
    incluye_igv: bool = False,
    aplicar_igv: bool = True,
    cuenta_existencia: str = CUENTA_MERCADERIAS,
    cuenta_credito: str = CUENTA_PROVEEDORES,
    es_credito: bool = False,
    porcentaje_efectivo: MontoEntrada | None = None,
    efectivo_explicito: bool = False,
    supuestos: list[Supuesto] | None = None,
) -> Asiento:
    """Crea un asiento único de compra de existencias en formato combinado (20/40/60/61)."""
    cuenta_ex = obtener_catalogo().validar_para_asiento(cuenta_existencia)
    if cuenta_ex.elemento != 2 or cuenta_ex.es_correctora:
        raise CuentaInvalidaError(
            f"La cuenta de existencias '{cuenta_ex.codigo}' debe pertenecer al elemento 2 (no 29)."
        )

    referencia = numero_a_circulo(numero_operacion)
    base, igv, total = _resolver_base_e_igv(monto, incluye_igv=incluye_igv, aplicar_igv=aplicar_igv)

    explicacion_base = (
        f"Base imponible desglosada de {total} (÷ 1.18)"
        if aplicar_igv and incluye_igv
        else "Valor de compra directo del enunciado"
    )

    lineas: list[LineaAsiento] = [
        LineaAsiento(
            cuenta_codigo=cuenta_ex.codigo,
            debe=base,
            explicacion_monto=explicacion_base,
        )
    ]
    if igv > Decimal("0.00"):
        lineas.append(
            LineaAsiento(
                cuenta_codigo=CUENTA_IGV,
                debe=igv,
                explicacion_monto=f"IGV compras 18% × {base} (crédito fiscal)",
                es_igv=True,
            )
        )

    # Cuentas puente de tránsito (saldo neto siempre 0 según regla 6)
    lineas.extend(
        [
            LineaAsiento(
                cuenta_codigo=CUENTA_COMPRAS,
                debe=base,
                explicacion_monto=f"Registro de compra en tránsito (base {base})",
            ),
            LineaAsiento(
                cuenta_codigo=CUENTA_VARIACION_INVENTARIOS,
                debe=base,
                explicacion_monto=f"Variación de existencias en tránsito (base {base})",
            ),
            LineaAsiento(
                cuenta_codigo=CUENTA_COMPRAS,
                haber=base,
                explicacion_monto="Salda cuenta de tránsito 60 (saldo neto 0)",
            ),
            LineaAsiento(
                cuenta_codigo=CUENTA_VARIACION_INVENTARIOS,
                haber=base,
                explicacion_monto="Salda cuenta de tránsito 61 (saldo neto 0)",
            ),
        ]
    )

    lineas.extend(
        _construir_lineas_pago_o_cobro(
            total=total,
            lado=LadoContable.HABER,
            cuenta_credito=cuenta_credito,
            es_credito=es_credito,
            porcentaje_efectivo=porcentaje_efectivo,
            efectivo_explicito=efectivo_explicito,
            referencia=referencia,
            tipo_operacion="compra",
            actividad_flujo=ActividadFlujo.OPERACION,
            supuestos=supuestos,
            explicacion_total=f"total compra {total} = base {base} + IGV {igv}",
        )
    )

    return Asiento(
        referencia=referencia,
        numero_operacion=numero_operacion,
        glosa=glosa,
        lineas=lineas,
    )


def crear_asiento_venta(
    *,
    numero_operacion: int,
    monto: MontoEntrada,
    glosa: str = "Por la venta de mercaderías",
    incluye_igv: bool = False,
    aplicar_igv: bool = True,
    cuenta_ingreso: str = CUENTA_VENTAS,
    redirigir_elemento_7: bool = True,
    cuenta_credito: str = CUENTA_CLIENTES,
    es_credito: bool = False,
    porcentaje_efectivo: MontoEntrada | None = None,
    efectivo_explicito: bool = False,
    costo_ventas: MontoEntrada | None = None,
    cuenta_existencia: str = CUENTA_MERCADERIAS,
    supuestos: list[Supuesto] | None = None,
) -> Asiento:
    """Crea un asiento único de venta con IGV e integra el costo de ventas (69/20) si aplica."""
    referencia = numero_a_circulo(numero_operacion)
    cuenta_70 = normalizar_o_validar_cuenta_ingreso(
        cuenta_ingreso,
        referencia=referencia,
        supuestos=supuestos,
        redirigir_elemento_7=redirigir_elemento_7,
    )
    base, igv, total = _resolver_base_e_igv(monto, incluye_igv=incluye_igv, aplicar_igv=aplicar_igv)

    explicacion_base = (
        f"Valor de venta desglosado de {total} (÷ 1.18)"
        if aplicar_igv and incluye_igv
        else "Valor de venta directo del enunciado"
    )

    lineas = _construir_lineas_pago_o_cobro(
        total=total,
        lado=LadoContable.DEBE,
        cuenta_credito=cuenta_credito,
        es_credito=es_credito,
        porcentaje_efectivo=porcentaje_efectivo,
        efectivo_explicito=efectivo_explicito,
        referencia=referencia,
        tipo_operacion="venta",
        actividad_flujo=ActividadFlujo.OPERACION,
        supuestos=supuestos,
        explicacion_total=f"total venta {total} = base {base} + IGV {igv}",
    )

    lineas.append(
        LineaAsiento(
            cuenta_codigo=cuenta_70,
            haber=base,
            explicacion_monto=explicacion_base,
        )
    )
    if igv > Decimal("0.00"):
        lineas.append(
            LineaAsiento(
                cuenta_codigo=CUENTA_IGV,
                haber=igv,
                explicacion_monto=f"IGV ventas 18% × {base} (débito fiscal)",
                es_igv=True,
            )
        )

    if costo_ventas is not None:
        cv = redondear_moneda(costo_ventas)
        if cv <= Decimal("0.00"):
            raise ReglaContableError("El costo de ventas asociado debe ser mayor que cero.")
        lineas.extend(
            [
                LineaAsiento(
                    cuenta_codigo=CUENTA_COSTO_VENTAS,
                    debe=cv,
                    explicacion_monto=f"Costo de ventas de la operación {referencia}",
                ),
                LineaAsiento(
                    cuenta_codigo=cuenta_existencia,
                    haber=cv,
                    explicacion_monto=f"Salida de existencias por venta {referencia}",
                ),
            ]
        )

    return Asiento(
        referencia=referencia,
        numero_operacion=numero_operacion,
        glosa=glosa,
        lineas=lineas,
    )


def crear_asiento_consumo_mercaderias(
    *,
    existencias_iniciales: MontoEntrada,
    compras: MontoEntrada,
    existencias_finales: MontoEntrada,
    numero_operacion: int | None = None,
    es_cv_independiente: bool = False,
    cuenta_existencia: str = CUENTA_MERCADERIAS,
    glosa: str = "Por el costo de ventas (consumo del periodo)",
    supuestos: list[Supuesto] | None = None,
) -> Asiento:
    """Calcula Consumo = SI + Compras - EF y genera Debe 69 / Haber 20."""
    si = redondear_moneda(existencias_iniciales)
    comp = redondear_moneda(compras)
    ef = redondear_moneda(existencias_finales)
    if si < Decimal("0.00") or comp < Decimal("0.00") or ef < Decimal("0.00"):
        raise ReglaContableError("Las existencias y compras no pueden ser negativas.")
    consumo = si + comp - ef
    if consumo <= Decimal("0.00"):
        raise ReglaContableError(
            f"El consumo calculado debe ser mayor que cero (SI={si} + Compras={comp} - EF={ef} = {consumo})."
        )

    explicacion = f"Consumo = SI ({si}) + Compras ({comp}) - EF ({ef}) = {consumo}"
    lineas = [
        LineaAsiento(
            cuenta_codigo=CUENTA_COSTO_VENTAS,
            debe=consumo,
            explicacion_monto=explicacion,
        ),
        LineaAsiento(
            cuenta_codigo=cuenta_existencia,
            haber=consumo,
            explicacion_monto=explicacion,
        ),
    ]

    if es_cv_independiente:
        if supuestos is not None:
            supuestos.append(
                Supuesto(
                    categoria=CategoriaSupuesto.COSTO_VENTAS,
                    referencia="CV",
                    descripcion=(
                        "El costo de ventas no pudo asociarse a una operación numerada; "
                        f"se registró con referencia 'CV' ({explicacion})."
                    ),
                )
            )
        return Asiento(
            referencia="CV",
            numero_operacion=None,
            glosa=glosa,
            lineas=lineas,
            tipo_asiento=TipoAsiento.CV_INDEPENDIENTE,
            es_cv_independiente=True,
        )

    if numero_operacion is None:
        raise ReglaContableError(
            "Debe indicar numero_operacion o marcar es_cv_independiente=True."
        )
    return Asiento(
        referencia=numero_a_circulo(numero_operacion),
        numero_operacion=numero_operacion,
        glosa=glosa,
        lineas=lineas,
    )


def crear_asiento_manual(
    *,
    numero_operacion: int,
    glosa: str,
    lineas: list[LineaAsiento],
    tipo_asiento: TipoAsiento = TipoAsiento.OPERACION,
) -> Asiento:
    """Construye y valida un asiento manual general para cualquier operación permitida."""
    return Asiento(
        referencia=numero_a_circulo(numero_operacion),
        numero_operacion=numero_operacion,
        glosa=glosa,
        lineas=lineas,
        tipo_asiento=tipo_asiento,
    )
