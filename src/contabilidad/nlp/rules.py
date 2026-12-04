"""Capa 1 del motor híbrido: clasificación por reglas y generación automática de asientos."""

from __future__ import annotations

import re
from decimal import Decimal
from enum import Enum
from typing import Callable

from pydantic import BaseModel, Field

from contabilidad.config import (
    CUENTA_CAPITAL,
    CUENTA_CLIENTES,
    CUENTA_EFECTIVO,
    CUENTA_IGV,
    CUENTA_MERCADERIAS,
    CUENTA_PROVEEDORES,
    CUENTA_VENTAS,
)
from contabilidad.domain.models import (
    ActividadFlujo,
    Asiento,
    CategoriaSupuesto,
    LineaAsiento,
    Operacion,
    SaldoInicial,
    Supuesto,
)
from contabilidad.domain.referencias import numero_a_circulo
from contabilidad.engine.accounting import (
    calcular_igv,
    crear_asiento_compra_mercaderias,
    crear_asiento_consumo_mercaderias,
    crear_asiento_manual,
    crear_asiento_venta,
    desglosar_con_igv,
    redondear_moneda,
)
from contabilidad.nlp.extractor import (
    DatosExtraidos,
    ModalidadPago,
    ModoIGV,
    extraer_datos,
)
from contabilidad.nlp.splitter import parsear_excluidas, separar_enunciado


class TipoOperacion(str, Enum):
    """Tipos canónicos de operación contable reconocidos por el sistema."""

    COMPRA_MERCADERIAS = "COMPRA_MERCADERIAS"
    VENTA_MERCADERIAS = "VENTA_MERCADERIAS"
    CONSUMO_EXISTENCIAS = "CONSUMO_EXISTENCIAS"
    PLANILLA_REMUNERACIONES = "PLANILLA_REMUNERACIONES"
    PRESTAMO_RECIBIDO = "PRESTAMO_RECIBIDO"
    PAGO_PRESTAMO = "PAGO_PRESTAMO"
    COBRO_CXC = "COBRO_CXC"
    PAGO_CXP = "PAGO_CXP"
    GASTO_SERVICIOS = "GASTO_SERVICIOS"
    DEPRECIACION_AMORTIZACION = "DEPRECIACION_AMORTIZACION"
    COMPRA_ACTIVO_FIJO = "COMPRA_ACTIVO_FIJO"
    GASTO_TRIBUTOS = "GASTO_TRIBUTOS"
    PAGO_IMPUESTO_IGV = "PAGO_IMPUESTO_IGV"
    GASTO_ANTICIPADO = "GASTO_ANTICIPADO"
    APORTE_CAPITAL = "APORTE_CAPITAL"
    OTRO_INGRESO_A_70 = "OTRO_INGRESO_A_70"
    VENTA_INVERSIONES = "VENTA_INVERSIONES"
    OTROS_GASTOS_GESTION = "OTROS_GASTOS_GESTION"
    RESERVA_UTILIDADES = "RESERVA_UTILIDADES"
    DEVENGO_DIFERIDO = "DEVENGO_DIFERIDO"
    DESCONOCIDA = "DESCONOCIDA"


class ResultadoRegla(BaseModel):
    """Resultado completo de lectura y generación automática para una operación."""

    operacion: Operacion
    tipo_operacion: TipoOperacion
    confianza: float
    datos_extraidos: DatosExtraidos
    asiento: Asiento | None = None
    supuestos: list[Supuesto] = Field(default_factory=list)
    regla_aplicada: str


def _contiene_alguno(norm: str, patrones: tuple[str, ...]) -> bool:
    return any(re.search(rf"\b{p}\b", norm) for p in patrones)


def clasificar_operacion(datos: DatosExtraidos) -> tuple[TipoOperacion, float, str]:
    """Clasifica el tipo de operación mediante reglas ordenadas por especificidad."""
    norm = datos.texto_normalizado
    conceptos = set(datos.conceptos)

    if "depreciacion" in conceptos:
        return TipoOperacion.DEPRECIACION_AMORTIZACION, 0.94, "regla_depreciacion"

    if "consumo_inventario" in conceptos and not _contiene_alguno(norm, (r"vend\w*", r"venta\w*")):
        return TipoOperacion.CONSUMO_EXISTENCIAS, 0.92, "regla_consumo_existencias"

    es_pago = _contiene_alguno(norm, (r"paga\w*", r"pago", r"amortiza\w*", r"cancela\w*", r"abona\w*", r"devuelve\w*"))
    es_recepcion = _contiene_alguno(norm, (r"recib\w*", r"obtien\w*", r"obtuvo", r"solicit\w*", r"otorg\w*", r"desembols\w*", r"nos\s+presta\w*"))
    es_cobro = _contiene_alguno(norm, (r"cobr\w*", r"recuper\w*", r"recauda\w*")) or (
        es_recepcion and _contiene_alguno(norm, (r"pago\s+de\s+(?:un|una)?\s*documento",))
    )
    es_compra = _contiene_alguno(norm, (r"compra\w*", r"compr[eo]\w*", r"adquier\w*", r"adquiri\w*"))
    es_venta = _contiene_alguno(norm, (r"vend\w*", r"venta\w*"))
    es_ingreso_operativo = bool(
        re.search(r"\b(?:recibieron|percibieron|facturaron)\s+ingresos\b", norm)
    )

    if "reserva" in conceptos and not es_compra and not es_venta:
        return TipoOperacion.RESERVA_UTILIDADES, 0.92, "regla_reserva_utilidades"

    if "activo_diferido" in conceptos and not es_compra and not es_venta:
        return TipoOperacion.DEVENGO_DIFERIDO, 0.90, "regla_devengo_diferido"

    if es_venta and "inversiones" in conceptos:
        return TipoOperacion.VENTA_INVERSIONES, 0.92, "regla_venta_inversiones"

    if "prestamo" in conceptos or (
        re.search(r"\bintereses\b", norm)
        and _contiene_alguno(norm, (r"banco", r"documento", r"prestam\w*"))
        and "ganad" not in norm
    ):
        if es_pago or re.search(r"\b(?:reconocio|pendiente|se\s+pagaran)\b", norm):
            if not es_recepcion or "pago de" in norm:
                return TipoOperacion.PAGO_PRESTAMO, 0.93, "regla_pago_prestamo"
        return TipoOperacion.PRESTAMO_RECIBIDO, 0.91, "regla_prestamo_recibido"

    es_pago_tributo_directo = (
        "sunat" in datos.sujetos
        or bool(re.search(r"\b(?:tributos\s+adeudados|impuestos?\s+por\s+pagar|igv\s+por\s+pagar|pago\s+de(?:l)?\s+igv|impuesto\s+a\s+la\s+renta)\b", norm))
        or (
            "igv_pago" in conceptos
            and datos.modo_igv == ModoIGV.NO_ESPECIFICADO
            and not (conceptos & {"servicios", "planilla", "tributos", "mercaderias", "activo_fijo", "intangible", "donacion_otros", "anticipado"})
        )
    )
    if es_pago and es_pago_tributo_directo and not es_compra and not es_venta:
        return TipoOperacion.PAGO_IMPUESTO_IGV, 0.90, "regla_pago_igv"

    if es_cobro and _contiene_alguno(norm, (r"cuentas?\s+por\s+cobrar", r"facturas?\s+por\s+cobrar", r"letras?\s+por\s+cobrar", r"documentos?\s+por\s+cobrar", r"clientes?")):
        return TipoOperacion.COBRO_CXC, 0.93, "regla_cobro_cxc"

    if es_pago and _contiene_alguno(norm, (r"cuentas?\s+por\s+pagar", r"facturas?\s+por\s+pagar", r"letras?\s+por\s+pagar", r"proveedores?")):
        return TipoOperacion.PAGO_CXP, 0.93, "regla_pago_cxp"

    if "planilla" in conceptos:
        return TipoOperacion.PLANILLA_REMUNERACIONES, 0.93, "regla_planilla"

    if es_compra and ("activo_fijo" in conceptos or "intangible" in conceptos):
        return TipoOperacion.COMPRA_ACTIVO_FIJO, 0.92, "regla_compra_activo_fijo"

    if "donacion_otros" in conceptos and not es_venta:
        return TipoOperacion.OTROS_GASTOS_GESTION, 0.90, "regla_otros_gastos_gestion"

    if "anticipado" in conceptos and not _contiene_alguno(norm, (r"ganad\w*",)):
        return TipoOperacion.GASTO_ANTICIPADO, 0.89, "regla_gasto_anticipado"

    if es_compra or bool(conceptos & {"mercaderias", "materias_primas", "suministros"}) and not es_venta:
        return TipoOperacion.COMPRA_MERCADERIAS, 0.92, "regla_compra_existencias"

    if es_venta or es_ingreso_operativo:
        return TipoOperacion.VENTA_MERCADERIAS, 0.94, "regla_venta_mercaderias"

    if "otro_ingreso" in conceptos:
        return TipoOperacion.OTRO_INGRESO_A_70, 0.88, "regla_otro_ingreso_70"

    if "tributos" in conceptos:
        return TipoOperacion.GASTO_TRIBUTOS, 0.89, "regla_gasto_tributos"

    if "servicios" in conceptos:
        return TipoOperacion.GASTO_SERVICIOS, 0.88, "regla_gasto_servicios"

    if "capital" in conceptos:
        return TipoOperacion.APORTE_CAPITAL, 0.90, "regla_aporte_capital"

    return TipoOperacion.DESCONOCIDA, 0.25, "sin_coincidencia"


def _resolver_igv_flags(datos: DatosExtraidos, igv_por_defecto: bool) -> tuple[bool, bool]:
    """Devuelve (aplicar_igv, incluye_igv) según los marcadores del enunciado."""
    if datos.modo_igv == ModoIGV.SIN_IGV:
        return False, False
    if datos.modo_igv == ModoIGV.ANADIR:
        return True, False
    if datos.modo_igv == ModoIGV.INCLUIDO:
        return True, True
    return igv_por_defecto, False


def _es_credito_y_efectivo_explicito(datos: DatosExtraidos) -> tuple[bool, bool]:
    return (
        datos.modalidad_pago == ModalidadPago.CREDITO_EXPLICITO,
        datos.modalidad_pago == ModalidadPago.EFECTIVO_EXPLICITO,
    )


def _registrar_supuesto_efectivo(
    datos: DatosExtraidos,
    referencia: str,
    supuestos: list[Supuesto],
    descripcion_op: str,
) -> None:
    if datos.modalidad_pago == ModalidadPago.NO_ESPECIFICADO:
        supuestos.append(
            Supuesto(
                categoria=CategoriaSupuesto.EFECTIVO_DEFAULT,
                referencia=referencia,
                descripcion=(
                    f"La operación {referencia} ({descripcion_op}) no especifica crédito; "
                    "se asume en efectivo (cuenta 10) según la regla 4B."
                ),
            )
        )


def _resolver_contrapartida_pago(
    *,
    monto: Decimal,
    datos: DatosExtraidos,
    referencia: str,
    cuenta_credito: str,
    actividad_flujo: ActividadFlujo,
    lado: str,
    explicacion: str,
    supuestos: list[Supuesto],
    descripcion_op: str,
) -> list[LineaAsiento]:
    """Construye líneas de cobro/pago (10 y/o cuenta por cobrar/pagar) sin duplicación."""
    lineas: list[LineaAsiento] = []

    def _crear(codigo: str, valor: Decimal, detalle: str, flujo: ActividadFlujo) -> LineaAsiento:
        if lado == "DEBE":
            return LineaAsiento(
                cuenta_codigo=codigo,
                debe=valor,
                explicacion_monto=detalle,
                actividad_flujo=flujo,
            )
        return LineaAsiento(
            cuenta_codigo=codigo,
            haber=valor,
            explicacion_monto=detalle,
            actividad_flujo=flujo,
        )

    if datos.modalidad_pago == ModalidadPago.PARCIAL and datos.porcentaje_efectivo is not None:
        pct = datos.porcentaje_efectivo
        m_ef = redondear_moneda(monto * pct / Decimal("100"))
        m_cred = monto - m_ef
        if m_ef > Decimal("0"):
            lineas.append(_crear(CUENTA_EFECTIVO, m_ef, f"{pct}% en efectivo de {monto}", actividad_flujo))
        if m_cred > Decimal("0"):
            lineas.append(_crear(cuenta_credito, m_cred, f"{Decimal('100') - pct}% pendiente de {monto}", ActividadFlujo.NO_APLICA))
        return lineas

    if datos.modalidad_pago == ModalidadPago.CREDITO_EXPLICITO:
        lineas.append(_crear(cuenta_credito, monto, f"Pendiente / al crédito: {explicacion}", ActividadFlujo.NO_APLICA))
        return lineas

    _registrar_supuesto_efectivo(datos, referencia, supuestos, descripcion_op)
    lineas.append(_crear(CUENTA_EFECTIVO, monto, explicacion, actividad_flujo))
    return lineas


def inicializar_saldos_acumulados(
    saldos_iniciales: list[SaldoInicial] | None,
) -> dict[str, Decimal]:
    """Construye un mapa codigo -> saldo neto deudor (debe - haber) desde el Balance Inicial."""
    acum: dict[str, Decimal] = {}
    for s in saldos_iniciales or []:
        signo = Decimal("1") if s.lado.value == "DEBE" else Decimal("-1")
        acum[s.cuenta_codigo] = acum.get(s.cuenta_codigo, Decimal("0.00")) + signo * s.monto
    return acum


def actualizar_saldos_acumulados(
    saldos_acumulados: dict[str, Decimal],
    asiento: Asiento | None,
) -> None:
    """Actualiza el mapa de saldos acumulados con las líneas de un asiento generado."""
    if asiento is None:
        return
    for l in asiento.lineas:
        saldos_acumulados[l.cuenta_codigo] = (
            saldos_acumulados.get(l.cuenta_codigo, Decimal("0.00")) + l.debe - l.haber
        )


def _saldo_acumulado_positivo(
    saldos_acumulados: dict[str, Decimal] | None,
    saldos_iniciales: list[SaldoInicial] | None,
    cuentas: tuple[str, ...],
    *,
    lado_acreedor: bool = False,
) -> tuple[str, Decimal] | None:
    if saldos_acumulados:
        total = Decimal("0.00")
        primera: str | None = None
        for cod in cuentas:
            raw = saldos_acumulados.get(cod, Decimal("0.00"))
            val = -raw if lado_acreedor else raw
            if val > Decimal("0.00"):
                if primera is None:
                    primera = cod
                total += val
        if total > Decimal("0.00") and primera is not None:
            return primera, total
    return _saldo_inicial_de(saldos_iniciales, cuentas)


def _saldo_inicial_de(saldos: list[SaldoInicial] | None, cuentas: tuple[str, ...]) -> tuple[str, Decimal] | None:
    if not saldos:
        return None
    for codigo in cuentas:
        total = sum((s.monto for s in saldos if s.cuenta_codigo == codigo), Decimal("0.00"))
        if total > Decimal("0.00"):
            return codigo, total
    return None


def _gen_compra_mercaderias(
    op: Operacion,
    datos: DatosExtraidos,
    supuestos: list[Supuesto],
    **kwargs: object,
) -> Asiento | None:
    if datos.monto_principal is None:
        return None
    igv_def = bool(kwargs.get("igv_por_defecto", False))
    aplicar_igv, incluye_igv = _resolver_igv_flags(datos, igv_def)
    es_credito, ef_explicito = _es_credito_y_efectivo_explicito(datos)

    cuenta_ex = CUENTA_MERCADERIAS
    if "materias_primas" in datos.conceptos:
        cuenta_ex = "24"
    elif "suministros" in datos.conceptos:
        cuenta_ex = "25"

    cuenta_cred = "43" if "relacionadas" in datos.sujetos else CUENTA_PROVEEDORES
    return crear_asiento_compra_mercaderias(
        numero_operacion=op.numero_original,
        monto=datos.monto_principal,
        glosa=f"Por la compra de existencias ({op.simbolo_ref})",
        incluye_igv=incluye_igv,
        aplicar_igv=aplicar_igv,
        cuenta_existencia=cuenta_ex,
        cuenta_credito=cuenta_cred,
        es_credito=es_credito,
        porcentaje_efectivo=datos.porcentaje_efectivo,
        efectivo_explicito=ef_explicito,
        supuestos=supuestos,
    )


def _gen_venta_mercaderias(
    op: Operacion,
    datos: DatosExtraidos,
    supuestos: list[Supuesto],
    **kwargs: object,
) -> Asiento | None:
    if datos.monto_principal is None:
        return None
    igv_def = bool(kwargs.get("igv_por_defecto", False))
    aplicar_igv, incluye_igv = _resolver_igv_flags(datos, igv_def)
    es_credito, ef_explicito = _es_credito_y_efectivo_explicito(datos)

    base = (
        desglosar_con_igv(datos.monto_principal)[0]
        if (aplicar_igv and incluye_igv)
        else redondear_moneda(datos.monto_principal)
    )
    costo_ventas = datos.costo_ventas
    if costo_ventas is None and datos.porcentaje_costo_ventas is not None:
        costo_ventas = redondear_moneda(base * datos.porcentaje_costo_ventas / Decimal("100"))
    elif costo_ventas is None and datos.porcentaje_margen is not None:
        pct_margen = datos.porcentaje_margen
        costo_ventas = redondear_moneda(base * (Decimal("100") - pct_margen) / Decimal("100"))
        supuestos.append(
            Supuesto(
                categoria=CategoriaSupuesto.COSTO_VENTAS,
                referencia=op.simbolo_ref,
                descripcion=(
                    f"En {op.simbolo_ref} se indica ganancia del {pct_margen}% sobre la venta; "
                    f"se estima Costo de ventas = {base:,.2f} × (100% − {pct_margen}%) = S/ {costo_ventas:,.2f}."
                ),
            )
        )

    cuenta_cred = "13" if "relacionadas" in datos.sujetos else CUENTA_CLIENTES
    return crear_asiento_venta(
        numero_operacion=op.numero_original,
        monto=datos.monto_principal,
        glosa=f"Por la venta de mercaderías ({op.simbolo_ref})",
        incluye_igv=incluye_igv,
        aplicar_igv=aplicar_igv,
        cuenta_ingreso=CUENTA_VENTAS,
        cuenta_credito=cuenta_cred,
        es_credito=es_credito,
        porcentaje_efectivo=datos.porcentaje_efectivo,
        efectivo_explicito=ef_explicito,
        costo_ventas=costo_ventas,
        supuestos=supuestos,
    )


def _gen_consumo_existencias(
    op: Operacion,
    datos: DatosExtraidos,
    supuestos: list[Supuesto],
    **kwargs: object,
) -> Asiento | None:
    saldos = kwargs.get("saldos_iniciales") or []
    compras = Decimal(str(kwargs.get("compras_acumuladas", Decimal("0.00"))))
    if datos.existencias_finales is not None:
        si_info = _saldo_inicial_de(saldos, ("20",))
        si = si_info[1] if si_info else Decimal("0.00")
        return crear_asiento_consumo_mercaderias(
            existencias_iniciales=si,
            compras=compras,
            existencias_finales=datos.existencias_finales,
            numero_operacion=op.numero_original,
            supuestos=supuestos,
        )
    if datos.monto_principal is None:
        return None
    monto = redondear_moneda(datos.monto_principal)
    return crear_asiento_manual(
        numero_operacion=op.numero_original,
        glosa=f"Por el costo de ventas ({op.simbolo_ref})",
        lineas=[
            LineaAsiento(cuenta_codigo="69", debe=monto, explicacion_monto="Dato directo del costo de ventas"),
            LineaAsiento(cuenta_codigo="20", haber=monto, explicacion_monto="Salida de mercaderías vendidas"),
        ],
    )


def _gen_planilla(
    op: Operacion,
    datos: DatosExtraidos,
    supuestos: list[Supuesto],
    **kwargs: object,
) -> Asiento | None:
    if datos.monto_principal is None:
        return None
    monto = redondear_moneda(datos.monto_principal)
    if datos.porcentaje_cts is not None and datos.porcentaje_cts > Decimal("0"):
        cts = redondear_moneda(monto * datos.porcentaje_cts / Decimal("100"))
        total_62 = monto + cts
        supuestos.append(
            Supuesto(
                categoria=CategoriaSupuesto.ELECCION_CUENTA,
                referencia=op.simbolo_ref,
                descripcion=(
                    f"Planilla {op.simbolo_ref}: remuneraciones S/ {monto:,.2f} en efectivo (10) "
                    f"más provisión CTS {datos.porcentaje_cts}% = S/ {cts:,.2f} (41); total en 62 = S/ {total_62:,.2f}."
                ),
            )
        )
        return crear_asiento_manual(
            numero_operacion=op.numero_original,
            glosa=f"Por los gastos de personal y provisión CTS ({op.simbolo_ref})",
            lineas=[
                LineaAsiento(
                    cuenta_codigo="62",
                    debe=total_62,
                    explicacion_monto=f"Remuneraciones ({monto}) + CTS {datos.porcentaje_cts}% ({cts})",
                ),
                LineaAsiento(
                    cuenta_codigo=CUENTA_EFECTIVO,
                    haber=monto,
                    explicacion_monto=f"Pago directo de planillas ({monto})",
                    actividad_flujo=ActividadFlujo.OPERACION,
                ),
                LineaAsiento(
                    cuenta_codigo="41",
                    haber=cts,
                    explicacion_monto=f"Provisión CTS por pagar ({datos.porcentaje_cts}% × {monto})",
                ),
            ],
        )

    lineas = [
        LineaAsiento(
            cuenta_codigo="62",
            debe=monto,
            explicacion_monto="Dato directo de remuneraciones/planilla",
        )
    ]
    lineas.extend(
        _resolver_contrapartida_pago(
            monto=monto,
            datos=datos,
            referencia=op.simbolo_ref,
            cuenta_credito="41",
            actividad_flujo=ActividadFlujo.OPERACION,
            lado="HABER",
            explicacion=f"Pago de planilla ({monto})",
            supuestos=supuestos,
            descripcion_op="planilla de remuneraciones",
        )
    )
    return crear_asiento_manual(
        numero_operacion=op.numero_original,
        glosa=f"Por los gastos de personal ({op.simbolo_ref})",
        lineas=lineas,
    )


def _gen_prestamo_recibido(
    op: Operacion,
    datos: DatosExtraidos,
    supuestos: list[Supuesto],
    **kwargs: object,
) -> Asiento | None:
    if datos.monto_principal is None:
        return None
    monto = redondear_moneda(datos.monto_principal)
    return crear_asiento_manual(
        numero_operacion=op.numero_original,
        glosa=f"Por el préstamo bancario recibido ({op.simbolo_ref})",
        lineas=[
            LineaAsiento(
                cuenta_codigo=CUENTA_EFECTIVO,
                debe=monto,
                explicacion_monto="Desembolso recibido en efectivo/banco",
                actividad_flujo=ActividadFlujo.FINANCIAMIENTO,
            ),
            LineaAsiento(
                cuenta_codigo="45",
                haber=monto,
                explicacion_monto="Obligación financiera contraída",
            ),
        ],
    )


def _gen_pago_prestamo(
    op: Operacion,
    datos: DatosExtraidos,
    supuestos: list[Supuesto],
    **kwargs: object,
) -> Asiento | None:
    norm = datos.texto_normalizado
    es_solo_intereses = (
        re.search(r"\bintereses\b", norm) is not None
        and datos.intereses is not None
        and len(datos.montos) <= 1
        and not _contiene_alguno(norm, (r"cuota", r"capital", r"parte\s+de"))
    )
    if es_solo_intereses and datos.intereses is not None:
        interes = redondear_moneda(datos.intereses)
        es_pendiente = (
            datos.modalidad_pago == ModalidadPago.CREDITO_EXPLICITO
            or bool(re.search(r"\b(?:queda\s+pendiente|se\s+pagaran)\b", norm))
        )
        if es_pendiente:
            return crear_asiento_manual(
                numero_operacion=op.numero_original,
                glosa=f"Por el reconocimiento de intereses por pagar ({op.simbolo_ref})",
                lineas=[
                    LineaAsiento(cuenta_codigo="67", debe=interes, explicacion_monto="Intereses devengados del periodo"),
                    LineaAsiento(cuenta_codigo="45", haber=interes, explicacion_monto="Intereses pendientes de pago"),
                ],
            )
        _registrar_supuesto_efectivo(datos, op.simbolo_ref, supuestos, "pago de intereses financieros")
        return crear_asiento_manual(
            numero_operacion=op.numero_original,
            glosa=f"Por el pago de intereses financieros ({op.simbolo_ref})",
            lineas=[
                LineaAsiento(cuenta_codigo="67", debe=interes, explicacion_monto="Intereses financieros (dato directo)"),
                LineaAsiento(
                    cuenta_codigo=CUENTA_EFECTIVO,
                    haber=interes,
                    explicacion_monto="Salida de efectivo por intereses",
                    actividad_flujo=ActividadFlujo.FINANCIAMIENTO,
                ),
            ],
        )

    if datos.monto_principal is None:
        return None
    capital = redondear_moneda(datos.monto_principal)
    interes = redondear_moneda(datos.intereses) if datos.intereses is not None else Decimal("0.00")

    if interes > Decimal("0.00") and re.search(r"\b(?:incluye|incluidos?|de\s+los\s+cuales)\b", norm):
        total = capital
        capital = total - interes
        exp_cap = f"Amortización capital = cuota ({total}) - intereses ({interes})"
    else:
        total = capital + interes
        exp_cap = "Amortización de capital del préstamo (dato directo)"

    if capital <= Decimal("0.00"):
        return None

    _registrar_supuesto_efectivo(datos, op.simbolo_ref, supuestos, "pago de préstamo")
    lineas: list[LineaAsiento] = [
        LineaAsiento(cuenta_codigo="45", debe=capital, explicacion_monto=exp_cap)
    ]
    if interes > Decimal("0.00"):
        lineas.append(
            LineaAsiento(
                cuenta_codigo="67",
                debe=interes,
                explicacion_monto="Intereses financieros del periodo (dato directo)",
            )
        )
    lineas.append(
        LineaAsiento(
            cuenta_codigo=CUENTA_EFECTIVO,
            haber=total,
            explicacion_monto=f"Desembolso total préstamo ({capital} capital + {interes} intereses)",
            actividad_flujo=ActividadFlujo.FINANCIAMIENTO,
        )
    )
    return crear_asiento_manual(
        numero_operacion=op.numero_original,
        glosa=f"Por el pago de obligación financiera ({op.simbolo_ref})",
        lineas=lineas,
    )


def _gen_cobro_o_pago_saldo(
    op: Operacion,
    datos: DatosExtraidos,
    supuestos: list[Supuesto],
    *,
    es_cobro: bool,
    saldos_iniciales: list[SaldoInicial] | None,
    saldos_acumulados: dict[str, Decimal] | None = None,
) -> Asiento | None:
    cuentas_candidatas = (
        ("13", "12", "14", "16") if "relacionadas" in datos.sujetos else ("12", "13", "14", "16")
    ) if es_cobro else (
        ("43", "42", "41", "46") if "relacionadas" in datos.sujetos else ("42", "43", "41", "46")
    )
    cuenta_saldo = cuentas_candidatas[0]
    monto: Decimal | None = None
    explicacion = ""

    if datos.porcentaje_saldo is not None:
        encontrado = _saldo_acumulado_positivo(
            saldos_acumulados,
            saldos_iniciales,
            cuentas_candidatas,
            lado_acreedor=(not es_cobro),
        )
        if encontrado is None:
            return None
        cuenta_saldo, saldo_base = encontrado
        monto = redondear_moneda(saldo_base * datos.porcentaje_saldo / Decimal("100"))
        explicacion = f"{datos.porcentaje_saldo}% × saldo cuenta {cuenta_saldo} ({saldo_base})"
    elif datos.monto_principal is not None:
        monto = redondear_moneda(datos.monto_principal)
        explicacion = "Monto directo cobrado/pagado del saldo"

    if monto is None or monto <= Decimal("0.00"):
        return None

    _registrar_supuesto_efectivo(
        datos,
        op.simbolo_ref,
        supuestos,
        "cobro de cuentas por cobrar" if es_cobro else "pago de cuentas por pagar",
    )
    if es_cobro:
        lineas = [
            LineaAsiento(
                cuenta_codigo=CUENTA_EFECTIVO,
                debe=monto,
                explicacion_monto=explicacion,
                actividad_flujo=ActividadFlujo.OPERACION,
            ),
            LineaAsiento(cuenta_codigo=cuenta_saldo, haber=monto, explicacion_monto=explicacion),
        ]
        glosa = f"Por el cobro de cuentas por cobrar ({op.simbolo_ref})"
    else:
        lineas = [
            LineaAsiento(cuenta_codigo=cuenta_saldo, debe=monto, explicacion_monto=explicacion),
            LineaAsiento(
                cuenta_codigo=CUENTA_EFECTIVO,
                haber=monto,
                explicacion_monto=explicacion,
                actividad_flujo=ActividadFlujo.OPERACION,
            ),
        ]
        glosa = f"Por el pago de cuentas por pagar ({op.simbolo_ref})"

    return crear_asiento_manual(
        numero_operacion=op.numero_original,
        glosa=glosa,
        lineas=lineas,
    )


def _gen_cobro_cxc(op: Operacion, datos: DatosExtraidos, supuestos: list[Supuesto], **kwargs: object) -> Asiento | None:
    return _gen_cobro_o_pago_saldo(
        op,
        datos,
        supuestos,
        es_cobro=True,
        saldos_iniciales=kwargs.get("saldos_iniciales"),  # type: ignore[arg-type]
        saldos_acumulados=kwargs.get("saldos_acumulados"),  # type: ignore[arg-type]
    )


def _gen_pago_cxp(op: Operacion, datos: DatosExtraidos, supuestos: list[Supuesto], **kwargs: object) -> Asiento | None:
    return _gen_cobro_o_pago_saldo(
        op,
        datos,
        supuestos,
        es_cobro=False,
        saldos_iniciales=kwargs.get("saldos_iniciales"),  # type: ignore[arg-type]
        saldos_acumulados=kwargs.get("saldos_acumulados"),  # type: ignore[arg-type]
    )


def _gen_depreciacion(op: Operacion, datos: DatosExtraidos, supuestos: list[Supuesto], **kwargs: object) -> Asiento | None:
    norm = datos.texto_normalizado
    cuenta_corr = "19" if "cobranza dudosa" in norm else (
        "29" if "desvalorizacion" in norm else "39"
    )
    if datos.monto_principal is not None:
        monto = redondear_moneda(datos.monto_principal)
        exp_debe = "Gasto por depreciación/valuación (dato directo)"
    elif datos.porcentajes:
        pct = datos.porcentajes[0]
        saldos_acum = kwargs.get("saldos_acumulados")  # type: ignore[assignment]
        saldos_ini = kwargs.get("saldos_iniciales")  # type: ignore[assignment]
        meses = int(kwargs.get("meses_periodo", 1) or 1)
        if cuenta_corr == "29":
            encontrado = _saldo_acumulado_positivo(saldos_acum, saldos_ini, ("20",))
            base = encontrado[1] if encontrado else Decimal("0.00")
            if base <= Decimal("0.00"):
                return None
            monto = redondear_moneda(base * pct / Decimal("100"))
            exp_debe = f"{pct}% del valor actual de existencias (20: {base:,.2f})"
        elif cuenta_corr == "19":
            encontrado = _saldo_acumulado_positivo(saldos_acum, saldos_ini, ("12", "13"))
            base = encontrado[1] if encontrado else Decimal("0.00")
            if base <= Decimal("0.00"):
                return None
            monto = redondear_moneda(base * pct / Decimal("100"))
            exp_debe = f"{pct}% del saldo de cuentas por cobrar ({base:,.2f})"
        else:
            encontrado = _saldo_acumulado_positivo(saldos_acum, saldos_ini, ("33", "34"))
            base = encontrado[1] if encontrado else Decimal("0.00")
            if base <= Decimal("0.00"):
                return None
            if datos.es_tasa_anual:
                monto = redondear_moneda(base * pct / Decimal("100") * Decimal(meses) / Decimal("12"))
                exp_debe = f"{pct}% anual ({meses}/12) × base 33 ({base:,.2f})"
                supuestos.append(
                    Supuesto(
                        categoria=CategoriaSupuesto.ELECCION_CUENTA,
                        referencia=op.simbolo_ref,
                        descripcion=(
                            f"Depreciación {op.simbolo_ref}: {pct}% anual = {pct}%/12 × {meses} mes(es) "
                            f"sobre base de la cuenta 33 al cierre (S/ {base:,.2f}) = S/ {monto:,.2f}."
                        ),
                    )
                )
            else:
                monto = redondear_moneda(base * pct / Decimal("100"))
                exp_debe = f"{pct}% × base 33 ({base:,.2f})"
    else:
        return None

    return crear_asiento_manual(
        numero_operacion=op.numero_original,
        glosa=f"Por la valuación/depreciación del periodo ({op.simbolo_ref})",
        lineas=[
            LineaAsiento(cuenta_codigo="68", debe=monto, explicacion_monto=exp_debe),
            LineaAsiento(cuenta_codigo=cuenta_corr, haber=monto, explicacion_monto="Acumulación en cuenta correctora"),
        ],
    )


def _gen_gasto_con_igv_opcional(
    *,
    op: Operacion,
    datos: DatosExtraidos,
    supuestos: list[Supuesto],
    cuenta_gasto: str,
    cuenta_credito: str,
    actividad_flujo: ActividadFlujo,
    glosa: str,
    aplicar_igv: bool,
    incluye_igv: bool,
    descripcion_op: str,
) -> Asiento | None:
    if datos.monto_principal is None:
        return None
    if aplicar_igv:
        if incluye_igv:
            base, igv = desglosar_con_igv(datos.monto_principal)
            total = redondear_moneda(datos.monto_principal)
            exp_base = f"Base desglosada de {total} (÷ 1.18)"
        else:
            base = redondear_moneda(datos.monto_principal)
            igv = calcular_igv(base)
            total = base + igv
            exp_base = "Importe base directo del enunciado"
    else:
        base = redondear_moneda(datos.monto_principal)
        igv = Decimal("0.00")
        total = base
        exp_base = "Importe directo del enunciado"

    lineas = [LineaAsiento(cuenta_codigo=cuenta_gasto, debe=base, explicacion_monto=exp_base)]
    if igv > Decimal("0.00"):
        lineas.append(
            LineaAsiento(
                cuenta_codigo=CUENTA_IGV,
                debe=igv,
                explicacion_monto=f"IGV 18% × {base} (crédito fiscal)",
                es_igv=True,
            )
        )
    lineas.extend(
        _resolver_contrapartida_pago(
            monto=total,
            datos=datos,
            referencia=op.simbolo_ref,
            cuenta_credito=cuenta_credito,
            actividad_flujo=actividad_flujo,
            lado="HABER",
            explicacion=f"Total {total} = base {base} + IGV {igv}",
            supuestos=supuestos,
            descripcion_op=descripcion_op,
        )
    )
    return crear_asiento_manual(numero_operacion=op.numero_original, glosa=glosa, lineas=lineas)


def _gen_compra_activo_fijo(op: Operacion, datos: DatosExtraidos, supuestos: list[Supuesto], **kwargs: object) -> Asiento | None:
    aplicar_igv, incluye_igv = _resolver_igv_flags(datos, bool(kwargs.get("igv_por_defecto", False)))
    cuenta_activo = "34" if "intangible" in datos.conceptos else "33"
    return _gen_gasto_con_igv_opcional(
        op=op,
        datos=datos,
        supuestos=supuestos,
        cuenta_gasto=cuenta_activo,
        cuenta_credito="46",
        actividad_flujo=ActividadFlujo.INVERSION,
        glosa=f"Por la compra de activo inmovilizado ({op.simbolo_ref})",
        aplicar_igv=aplicar_igv,
        incluye_igv=incluye_igv,
        descripcion_op="compra de activo fijo",
    )


def _gen_gasto_servicios(op: Operacion, datos: DatosExtraidos, supuestos: list[Supuesto], **kwargs: object) -> Asiento | None:
    aplicar_igv, incluye_igv = _resolver_igv_flags(datos, False)
    datos_uso = datos
    if len(datos.montos) > 1 and datos.modalidad_pago != ModalidadPago.PARCIAL:
        datos_uso = datos.model_copy(update={"monto_principal": sum(datos.montos, Decimal("0.00"))})
    return _gen_gasto_con_igv_opcional(
        op=op,
        datos=datos_uso,
        supuestos=supuestos,
        cuenta_gasto="63",
        cuenta_credito=CUENTA_PROVEEDORES,
        actividad_flujo=ActividadFlujo.OPERACION,
        glosa=f"Por servicios prestados por terceros ({op.simbolo_ref})",
        aplicar_igv=aplicar_igv,
        incluye_igv=incluye_igv,
        descripcion_op="gasto por servicios",
    )


def _gen_gasto_tributos(op: Operacion, datos: DatosExtraidos, supuestos: list[Supuesto], **kwargs: object) -> Asiento | None:
    return _gen_gasto_con_igv_opcional(
        op=op,
        datos=datos,
        supuestos=supuestos,
        cuenta_gasto="64",
        cuenta_credito=CUENTA_IGV,
        actividad_flujo=ActividadFlujo.OPERACION,
        glosa=f"Por gastos por tributos ({op.simbolo_ref})",
        aplicar_igv=False,
        incluye_igv=False,
        descripcion_op="pago de tributos",
    )


def _gen_gasto_anticipado(op: Operacion, datos: DatosExtraidos, supuestos: list[Supuesto], **kwargs: object) -> Asiento | None:
    aplicar_igv, incluye_igv = _resolver_igv_flags(datos, False)
    return _gen_gasto_con_igv_opcional(
        op=op,
        datos=datos,
        supuestos=supuestos,
        cuenta_gasto="18",
        cuenta_credito="46",
        actividad_flujo=ActividadFlujo.OPERACION,
        glosa=f"Por servicios contratados por anticipado ({op.simbolo_ref})",
        aplicar_igv=aplicar_igv,
        incluye_igv=incluye_igv,
        descripcion_op="servicio contratado por anticipado",
    )


def _gen_pago_igv(op: Operacion, datos: DatosExtraidos, supuestos: list[Supuesto], **kwargs: object) -> Asiento | None:
    if datos.monto_principal is None:
        return None
    monto = redondear_moneda(datos.monto_principal)
    _registrar_supuesto_efectivo(datos, op.simbolo_ref, supuestos, "pago de tributo/IGV")
    return crear_asiento_manual(
        numero_operacion=op.numero_original,
        glosa=f"Por el pago de tributos por pagar ({op.simbolo_ref})",
        lineas=[
            LineaAsiento(cuenta_codigo=CUENTA_IGV, debe=monto, explicacion_monto="Cancelación de tributo por pagar (dato directo)", es_igv=("igv" in datos.texto_normalizado)),
            LineaAsiento(cuenta_codigo=CUENTA_EFECTIVO, haber=monto, explicacion_monto="Salida de efectivo por pago de tributo", actividad_flujo=ActividadFlujo.OPERACION),
        ],
    )


def _gen_aporte_capital(op: Operacion, datos: DatosExtraidos, supuestos: list[Supuesto], **kwargs: object) -> Asiento | None:
    if datos.monto_principal is None:
        return None
    monto = redondear_moneda(datos.monto_principal)
    return crear_asiento_manual(
        numero_operacion=op.numero_original,
        glosa=f"Por el aporte de capital ({op.simbolo_ref})",
        lineas=[
            LineaAsiento(cuenta_codigo=CUENTA_EFECTIVO, debe=monto, explicacion_monto="Ingreso de aporte en efectivo", actividad_flujo=ActividadFlujo.FINANCIAMIENTO),
            LineaAsiento(cuenta_codigo=CUENTA_CAPITAL, haber=monto, explicacion_monto="Incremento de capital social"),
        ],
    )


def _gen_otro_ingreso_70(op: Operacion, datos: DatosExtraidos, supuestos: list[Supuesto], **kwargs: object) -> Asiento | None:
    if datos.monto_principal is None:
        return None
    aplicar_igv, incluye_igv = _resolver_igv_flags(datos, False)
    supuestos.append(
        Supuesto(
            categoria=CategoriaSupuesto.CUENTA_70,
            referencia=op.simbolo_ref,
            descripcion=(
                f"La operación {op.simbolo_ref} corresponde a otro ingreso; "
                "por la regla 4 del elemento 7 se registra únicamente en la cuenta 70 (Ventas)."
            ),
        )
    )
    return crear_asiento_venta(
        numero_operacion=op.numero_original,
        monto=datos.monto_principal,
        glosa=f"Por otros ingresos registrados en cuenta 70 ({op.simbolo_ref})",
        incluye_igv=incluye_igv,
        aplicar_igv=aplicar_igv,
        cuenta_ingreso=CUENTA_VENTAS,
        cuenta_credito="16",
        es_credito=(datos.modalidad_pago == ModalidadPago.CREDITO_EXPLICITO),
        porcentaje_efectivo=datos.porcentaje_efectivo,
        efectivo_explicito=(datos.modalidad_pago == ModalidadPago.EFECTIVO_EXPLICITO),
        supuestos=supuestos,
    )


def _gen_venta_inversiones(op: Operacion, datos: DatosExtraidos, supuestos: list[Supuesto], **kwargs: object) -> Asiento | None:
    if datos.cantidad_unidades is not None and datos.precio_unitario is not None:
        monto = redondear_moneda(datos.cantidad_unidades * datos.precio_unitario)
        exp = f"{datos.cantidad_unidades:g} acciones × {datos.precio_unitario:.2f} = {monto:,.2f}"
    elif datos.monto_principal is not None:
        monto = redondear_moneda(datos.monto_principal)
        exp = f"Importe directo de venta de inversiones ({monto:,.2f})"
    else:
        return None

    _registrar_supuesto_efectivo(datos, op.simbolo_ref, supuestos, "venta de inversiones")
    supuestos.append(
        Supuesto(
            categoria=CategoriaSupuesto.CUENTA_70,
            referencia=op.simbolo_ref,
            descripcion=(
                f"En {op.simbolo_ref} no se da el costo de las inversiones; se asume venta a su "
                "valor en libros sin utilidad ni pérdida, sin cuentas 75/77 ni IGV. En flujo se clasifica como inversión."
            ),
        )
    )
    return crear_asiento_manual(
        numero_operacion=op.numero_original,
        glosa=f"Por la venta de inversiones financieras ({op.simbolo_ref})",
        lineas=[
            LineaAsiento(
                cuenta_codigo=CUENTA_EFECTIVO,
                debe=monto,
                explicacion_monto=exp,
                actividad_flujo=ActividadFlujo.INVERSION,
            ),
            LineaAsiento(
                cuenta_codigo="11",
                haber=monto,
                explicacion_monto="Baja de inversiones financieras a valor en libros",
            ),
        ],
    )


def _gen_otros_gastos_gestion(op: Operacion, datos: DatosExtraidos, supuestos: list[Supuesto], **kwargs: object) -> Asiento | None:
    aplicar_igv, incluye_igv = _resolver_igv_flags(datos, False)
    return _gen_gasto_con_igv_opcional(
        op=op,
        datos=datos,
        supuestos=supuestos,
        cuenta_gasto="65",
        cuenta_credito="46",
        actividad_flujo=ActividadFlujo.OPERACION,
        glosa=f"Por otros gastos de gestión ({op.simbolo_ref})",
        aplicar_igv=aplicar_igv,
        incluye_igv=incluye_igv,
        descripcion_op="otros gastos de gestión",
    )


def _gen_reserva_utilidades(op: Operacion, datos: DatosExtraidos, supuestos: list[Supuesto], **kwargs: object) -> Asiento | None:
    saldos_acum = kwargs.get("saldos_acumulados")  # type: ignore[assignment]
    saldos_ini = kwargs.get("saldos_iniciales")  # type: ignore[assignment]
    if datos.monto_principal is not None:
        monto = redondear_moneda(datos.monto_principal)
        exp = "Monto directo reservado de resultados acumulados"
    elif datos.porcentajes:
        pct = datos.porcentajes[0]
        encontrado = _saldo_acumulado_positivo(saldos_acum, saldos_ini, ("59",), lado_acreedor=True)
        base = encontrado[1] if encontrado else Decimal("0.00")
        if base <= Decimal("0.00"):
            return None
        monto = redondear_moneda(base * pct / Decimal("100"))
        exp = f"{pct}% × saldo inicial cuenta 59 ({base:,.2f})"
        supuestos.append(
            Supuesto(
                categoria=CategoriaSupuesto.ELECCION_CUENTA,
                referencia=op.simbolo_ref,
                descripcion=(
                    f"Reserva {op.simbolo_ref}: {pct}% × S/ {base:,.2f} (SI de la 59) = S/ {monto:,.2f} "
                    "(Debe 59 / Haber 58). Como la 59 no lleva Cuenta T, solo aparece en la 58 y se descuenta en el Balance Final."
                ),
            )
        )
    else:
        return None

    return crear_asiento_manual(
        numero_operacion=op.numero_original,
        glosa=f"Por la reserva de utilidades de ejercicios anteriores ({op.simbolo_ref})",
        lineas=[
            LineaAsiento(
                cuenta_codigo="59",
                debe=monto,
                explicacion_monto=exp,
                permitir_59_reserva=True,
            ),
            LineaAsiento(
                cuenta_codigo="58",
                haber=monto,
                explicacion_monto="Constitución de reserva legal/estatutaria",
            ),
        ],
    )


def _gen_devengo_diferido(op: Operacion, datos: DatosExtraidos, supuestos: list[Supuesto], **kwargs: object) -> Asiento | None:
    saldos_acum = kwargs.get("saldos_acumulados")  # type: ignore[assignment]
    saldos_ini = kwargs.get("saldos_iniciales")  # type: ignore[assignment]
    encontrado = _saldo_acumulado_positivo(saldos_acum, saldos_ini, ("37", "18"))
    cuenta_dif = encontrado[0] if encontrado else "37"
    base = encontrado[1] if encontrado else Decimal("0.00")

    if datos.porcentajes and base > Decimal("0.00"):
        pct = datos.porcentajes[0]
        monto = redondear_moneda(base * pct / Decimal("100"))
        exp = f"{pct}% × cuenta {cuenta_dif} ({base:,.2f})"
    elif datos.monto_principal is not None:
        monto = redondear_moneda(datos.monto_principal)
        exp = f"Devengo directo de cuenta {cuenta_dif}"
    else:
        return None

    return crear_asiento_manual(
        numero_operacion=op.numero_original,
        glosa=f"Por el devengo de activos diferidos ({op.simbolo_ref})",
        lineas=[
            LineaAsiento(cuenta_codigo="63", debe=monto, explicacion_monto=exp),
            LineaAsiento(cuenta_codigo=cuenta_dif, haber=monto, explicacion_monto=f"Consumo de activo diferido ({cuenta_dif})"),
        ],
    )


_GENERADORES: dict[TipoOperacion, Callable[..., Asiento | None]] = {
    TipoOperacion.COMPRA_MERCADERIAS: _gen_compra_mercaderias,
    TipoOperacion.VENTA_MERCADERIAS: _gen_venta_mercaderias,
    TipoOperacion.CONSUMO_EXISTENCIAS: _gen_consumo_existencias,
    TipoOperacion.PLANILLA_REMUNERACIONES: _gen_planilla,
    TipoOperacion.PRESTAMO_RECIBIDO: _gen_prestamo_recibido,
    TipoOperacion.PAGO_PRESTAMO: _gen_pago_prestamo,
    TipoOperacion.COBRO_CXC: _gen_cobro_cxc,
    TipoOperacion.PAGO_CXP: _gen_pago_cxp,
    TipoOperacion.GASTO_SERVICIOS: _gen_gasto_servicios,
    TipoOperacion.DEPRECIACION_AMORTIZACION: _gen_depreciacion,
    TipoOperacion.COMPRA_ACTIVO_FIJO: _gen_compra_activo_fijo,
    TipoOperacion.GASTO_TRIBUTOS: _gen_gasto_tributos,
    TipoOperacion.PAGO_IMPUESTO_IGV: _gen_pago_igv,
    TipoOperacion.GASTO_ANTICIPADO: _gen_gasto_anticipado,
    TipoOperacion.APORTE_CAPITAL: _gen_aporte_capital,
    TipoOperacion.OTRO_INGRESO_A_70: _gen_otro_ingreso_70,
    TipoOperacion.VENTA_INVERSIONES: _gen_venta_inversiones,
    TipoOperacion.OTROS_GASTOS_GESTION: _gen_otros_gastos_gestion,
    TipoOperacion.RESERVA_UTILIDADES: _gen_reserva_utilidades,
    TipoOperacion.DEVENGO_DIFERIDO: _gen_devengo_diferido,
}


def generar_asiento_para_tipo(
    operacion: Operacion,
    tipo: TipoOperacion,
    datos: DatosExtraidos,
    *,
    saldos_iniciales: list[SaldoInicial] | None = None,
    saldos_acumulados: dict[str, Decimal] | None = None,
    compras_acumuladas: Decimal = Decimal("0.00"),
    igv_por_defecto: bool = False,
    meses_periodo: int = 1,
) -> tuple[Asiento | None, list[Supuesto]]:
    """Genera un asiento y sus supuestos para un TipoOperacion dado reutilizando Capa 1."""
    supuestos: list[Supuesto] = []
    generador = _GENERADORES.get(tipo)
    asiento = (
        generador(
            operacion,
            datos,
            supuestos,
            saldos_iniciales=saldos_iniciales,
            saldos_acumulados=saldos_acumulados,
            compras_acumuladas=compras_acumuladas,
            igv_por_defecto=igv_por_defecto,
            meses_periodo=meses_periodo,
        )
        if generador is not None
        else None
    )
    return asiento, supuestos


def generar_asiento_desde_operacion(
    operacion: Operacion,
    *,
    saldos_iniciales: list[SaldoInicial] | None = None,
    saldos_acumulados: dict[str, Decimal] | None = None,
    compras_acumuladas: Decimal = Decimal("0.00"),
    igv_por_defecto: bool = False,
    meses_periodo: int = 1,
) -> ResultadoRegla:
    """Clasifica una operación con Capa 1 (reglas) y construye su asiento sugerido."""
    datos = extraer_datos(operacion.texto)
    if operacion.excluida:
        return ResultadoRegla(
            operacion=operacion,
            tipo_operacion=TipoOperacion.DESCONOCIDA,
            confianza=1.0,
            datos_extraidos=datos,
            asiento=None,
            supuestos=[
                Supuesto(
                    categoria=CategoriaSupuesto.EXCLUSION,
                    referencia=operacion.simbolo_ref,
                    descripcion=f"Operación {operacion.simbolo_ref} excluida; no genera asiento.",
                )
            ],
            regla_aplicada="operacion_excluida",
        )

    tipo, confianza, regla = clasificar_operacion(datos)
    asiento, supuestos = generar_asiento_para_tipo(
        operacion,
        tipo,
        datos,
        saldos_iniciales=saldos_iniciales,
        saldos_acumulados=saldos_acumulados,
        compras_acumuladas=compras_acumuladas,
        igv_por_defecto=igv_por_defecto,
        meses_periodo=meses_periodo,
    )

    if asiento is None and tipo != TipoOperacion.DESCONOCIDA:
        confianza = min(confianza, 0.35)

    return ResultadoRegla(
        operacion=operacion,
        tipo_operacion=tipo,
        confianza=confianza,
        datos_extraidos=datos,
        asiento=asiento,
        supuestos=supuestos,
        regla_aplicada=regla,
    )


def procesar_enunciado(
    texto: str,
    *,
    excluidas: str | list[int] | None = None,
    saldos_iniciales: list[SaldoInicial] | None = None,
    igv_por_defecto: bool = False,
    meses_periodo: int = 1,
) -> list[ResultadoRegla]:
    """Segmenta un enunciado completo y genera asientos sugeridos para las operaciones activas."""
    lista_excluidas = (
        parsear_excluidas(excluidas) if isinstance(excluidas, str) else list(excluidas or [])
    )
    operaciones = separar_enunciado(texto, excluidas=lista_excluidas)

    resultados: list[ResultadoRegla] = []
    compras_20 = Decimal("0.00")
    saldos_acum = inicializar_saldos_acumulados(saldos_iniciales)
    for op in operaciones:
        res = generar_asiento_desde_operacion(
            op,
            saldos_iniciales=saldos_iniciales,
            saldos_acumulados=saldos_acum,
            compras_acumuladas=compras_20,
            igv_por_defecto=igv_por_defecto,
            meses_periodo=meses_periodo,
        )
        if res.asiento is not None:
            compras_20 += sum(
                (l.debe for l in res.asiento.lineas if l.cuenta_codigo == CUENTA_MERCADERIAS),
                Decimal("0.00"),
            )
            actualizar_saldos_acumulados(saldos_acum, res.asiento)
        resultados.append(res)
    return resultados
