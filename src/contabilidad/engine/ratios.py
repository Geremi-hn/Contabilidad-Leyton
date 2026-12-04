"""Motor de Ratios Financieros según clasificación y fórmulas del curso (Reglas 13 y 14)."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

from pydantic import BaseModel, Field

from contabilidad.config import CUENTAS_EXCLUIDAS_RATIOS, PRECISION_MONEDA
from contabilidad.domain.models import CategoriaSupuesto, Supuesto
from contabilidad.engine.assumptions import PaqueteEstadosFinancieros
from contabilidad.engine.statements import BalanceGeneral

CUENTAS_AC = ("10", "11", "12", "13", "14", "16", "18", "20")
CUENTAS_ANC = ("33", "34", "37")
CUENTAS_PC = ("40", "41", "42", "43", "44", "45", "46")
CUENTAS_PNC = ("48", "49")
CUENTAS_PATRIMONIO = ("50", "51", "52", "56", "57", "58", "59")
CUENTAS_CXC = ("12", "13", "14", "16")
CUENTAS_CXP = ("42", "43", "44", "46")
DIAS_ANIO = Decimal("365")


class FilaClasificacionRatios(BaseModel):
    """Fila de la tabla resumen de clasificación de cuentas para ratios."""

    grupo: str
    cuentas_detalle: list[str] = Field(default_factory=list)
    total: Decimal = Decimal("0.00")


class TablaClasificacionRatios(BaseModel):
    """Totales por grupo excluyendo estrictamente las cuentas 19, 29 y 39."""

    filas: list[FilaClasificacionRatios] = Field(default_factory=list)
    ac: Decimal = Decimal("0.00")
    anc: Decimal = Decimal("0.00")
    at_ratios: Decimal = Decimal("0.00")
    at_balance_final: Decimal = Decimal("0.00")
    pc: Decimal = Decimal("0.00")
    pnc: Decimal = Decimal("0.00")
    pt: Decimal = Decimal("0.00")
    patrimonio: Decimal = Decimal("0.00")
    cuentas_fuera_de_grupo: list[str] = Field(default_factory=list)
    nota_diferencia_at: str = ""


class ResultadoRatio(BaseModel):
    """Resultado completo de un ratio financiero con fórmula, cálculo e interpretación."""

    grupo: str
    nombre: str
    sigla: str
    formula: str
    calculo: str
    aplica: bool = True
    resultado: Decimal | None = None
    resultado_porcentaje: Decimal | None = None
    resultado_texto: str
    criterio_optimo: str
    cumple_optimo: bool | None = None
    interpretacion: str


class ReporteRatios(BaseModel):
    """Reporte consolidado de clasificación y los 18 ratios financieros."""

    clasificacion: TablaClasificacionRatios
    ratios: list[ResultadoRatio] = Field(default_factory=list)
    cok_porcentaje: Decimal | None = None
    supuestos_ratios: list[Supuesto] = Field(default_factory=list)

    def por_grupo(self, grupo: str) -> list[ResultadoRatio]:
        """Filtra los ratios pertenecientes a un grupo (LIQUIDEZ, SOLIDEZ, etc.)."""
        objetivo = grupo.strip().upper()
        return [r for r in self.ratios if r.grupo.upper() == objetivo]

    def obtener(self, sigla: str) -> ResultadoRatio:
        """Busca un ratio por su sigla (ej. 'RC', 'ROA')."""
        objetivo = sigla.strip().upper()
        for r in self.ratios:
            if r.sigla.upper() == objetivo:
                return r
        raise KeyError(f"No existe el ratio con sigla '{sigla}'.")


def _redondear(valor: Decimal) -> Decimal:
    return valor.quantize(PRECISION_MONEDA, rounding=ROUND_HALF_UP)


def _fmt(valor: Decimal) -> str:
    return f"S/ {valor:,.2f}"


def clasificar_cuentas_para_ratios(
    balance_final: BalanceGeneral,
) -> tuple[TablaClasificacionRatios, list[Supuesto]]:
    """Clasifica las cuentas del Balance Final según Regla 13 (sin 19, 29 ni 39)."""
    supuestos: list[Supuesto] = []
    detalles: dict[str, list[str]] = {
        "Activo Circulante (AC)": [],
        "Activo No Circulante (ANC)": [],
        "Pasivo Circulante (PC)": [],
        "Pasivo No Circulante (PNC)": [],
        "Patrimonio": [],
    }
    totales: dict[str, Decimal] = {k: Decimal("0.00") for k in detalles}
    fuera_de_grupo: list[str] = []

    def _acumular(grupo: str, codigo: str, nombre: str, monto: Decimal) -> None:
        totales[grupo] += monto
        detalles[grupo].append(f"{codigo} {nombre}: {_fmt(monto)}")

    for linea in balance_final.activos:
        c = linea.cuenta_codigo
        if c in CUENTAS_EXCLUIDAS_RATIOS:
            continue
        if c in CUENTAS_AC:
            _acumular("Activo Circulante (AC)", c, linea.cuenta_nombre, linea.monto)
        elif c in CUENTAS_ANC:
            _acumular("Activo No Circulante (ANC)", c, linea.cuenta_nombre, linea.monto)
        else:
            fuera_de_grupo.append(f"{c} {linea.cuenta_nombre} (Activo: {_fmt(linea.monto)})")

    for linea in balance_final.pasivos:
        c = linea.cuenta_codigo
        if c in CUENTAS_EXCLUIDAS_RATIOS:
            continue
        if c in CUENTAS_PC:
            _acumular("Pasivo Circulante (PC)", c, linea.cuenta_nombre, linea.monto)
        elif c in CUENTAS_PNC:
            _acumular("Pasivo No Circulante (PNC)", c, linea.cuenta_nombre, linea.monto)
        else:
            fuera_de_grupo.append(f"{c} {linea.cuenta_nombre} (Pasivo: {_fmt(linea.monto)})")

    for linea in balance_final.patrimonio:
        c = linea.cuenta_codigo
        if c in CUENTAS_PATRIMONIO:
            _acumular("Patrimonio", c, linea.cuenta_nombre, linea.monto)
        else:
            fuera_de_grupo.append(f"{c} {linea.cuenta_nombre} (Patrimonio: {_fmt(linea.monto)})")

    if fuera_de_grupo:
        supuestos.append(
            Supuesto(
                categoria=CategoriaSupuesto.RATIOS_NOTA,
                referencia="Ratios",
                descripcion=(
                    "Las siguientes cuentas del Balance Final no pertenecen a los grupos "
                    "estándar de ratios (Regla 13) y quedaron fuera del cálculo: "
                    + "; ".join(fuera_de_grupo)
                    + "."
                ),
            )
        )

    ac = totales["Activo Circulante (AC)"]
    anc = totales["Activo No Circulante (ANC)"]
    at_ratios = ac + anc
    pc = totales["Pasivo Circulante (PC)"]
    pnc = totales["Pasivo No Circulante (PNC)"]
    pt = pc + pnc
    patrimonio = totales["Patrimonio"]

    nota_at = (
        f"AT Ratios = {_fmt(at_ratios)} vs. Total Activo Balance Final = "
        f"{_fmt(balance_final.total_activo)} (los ratios excluyen estrictamente 19, 29 y 39)."
    )

    filas = [
        FilaClasificacionRatios(grupo="Activo Circulante (AC)", cuentas_detalle=detalles["Activo Circulante (AC)"], total=ac),
        FilaClasificacionRatios(grupo="Activo No Circulante (ANC)", cuentas_detalle=detalles["Activo No Circulante (ANC)"], total=anc),
        FilaClasificacionRatios(grupo="Activo Total Ratios (AT)", cuentas_detalle=["AC + ANC"], total=at_ratios),
        FilaClasificacionRatios(grupo="Pasivo Circulante (PC)", cuentas_detalle=detalles["Pasivo Circulante (PC)"], total=pc),
        FilaClasificacionRatios(grupo="Pasivo No Circulante (PNC)", cuentas_detalle=detalles["Pasivo No Circulante (PNC)"], total=pnc),
        FilaClasificacionRatios(grupo="Pasivo Total (PT)", cuentas_detalle=["PC + PNC"], total=pt),
        FilaClasificacionRatios(grupo="Patrimonio", cuentas_detalle=detalles["Patrimonio"], total=patrimonio),
    ]

    return (
        TablaClasificacionRatios(
            filas=filas,
            ac=ac,
            anc=anc,
            at_ratios=at_ratios,
            at_balance_final=balance_final.total_activo,
            pc=pc,
            pnc=pnc,
            pt=pt,
            patrimonio=patrimonio,
            cuentas_fuera_de_grupo=fuera_de_grupo,
            nota_diferencia_at=nota_at,
        ),
        supuestos,
    )


def _no_aplica(
    grupo: str,
    nombre: str,
    sigla: str,
    formula: str,
    criterio_optimo: str,
    faltante: str,
) -> ResultadoRatio:
    texto = f"No aplica: falta {faltante}"
    return ResultadoRatio(
        grupo=grupo,
        nombre=nombre,
        sigla=sigla,
        formula=formula,
        calculo=texto,
        aplica=False,
        resultado=None,
        resultado_porcentaje=None,
        resultado_texto=texto,
        criterio_optimo=criterio_optimo,
        cumple_optimo=None,
        interpretacion=texto,
    )


def _ratio_division(
    *,
    grupo: str,
    nombre: str,
    sigla: str,
    formula: str,
    numerador: Decimal,
    denominador: Decimal,
    calculo: str,
    criterio_optimo: str,
    faltante_den: str,
    faltante_num: str | None = None,
    es_porcentaje: bool = False,
    evaluador_optimo=None,
    interpretador=None,
) -> ResultadoRatio:
    if faltante_num is not None and numerador == Decimal("0.00"):
        return _no_aplica(grupo, nombre, sigla, formula, criterio_optimo, faltante_num)
    if denominador == Decimal("0.00"):
        return _no_aplica(grupo, nombre, sigla, formula, criterio_optimo, faltante_den)

    valor = _redondear(numerador / denominador)
    pct = _redondear((numerador / denominador) * Decimal("100")) if es_porcentaje else None
    texto = f"{valor:.2f} ({pct:.2f}%)" if pct is not None else f"{valor:.2f}"
    cumple = evaluador_optimo(valor, pct) if evaluador_optimo is not None else None
    interp = interpretador(valor, pct, cumple) if interpretador is not None else ""
    return ResultadoRatio(
        grupo=grupo,
        nombre=nombre,
        sigla=sigla,
        formula=formula,
        calculo=calculo,
        aplica=True,
        resultado=valor,
        resultado_porcentaje=pct,
        resultado_texto=texto,
        criterio_optimo=criterio_optimo,
        cumple_optimo=cumple,
        interpretacion=interp,
    )


def _evaluar_rentabilidad(
    *,
    nombre: str,
    sigla: str,
    formula: str,
    numerador: Decimal,
    denominador: Decimal,
    calculo: str,
    faltante_den: str,
    cok: Decimal | None,
    sujeto: str,
) -> ResultadoRatio:
    def _eval(val: Decimal, pct: Decimal | None) -> bool | None:
        if cok is None or pct is None:
            return None
        return pct > cok

    def _interp(val: Decimal, pct: Decimal | None, cumple: bool | None) -> str:
        assert pct is not None
        if cok is None:
            return f"{sujeto} fue de {pct:.2f}%. COK no dado: no se puede comparar."
        estado = "cumple (supera al COK)" if cumple else "no cumple (menor o igual al COK)"
        return f"{sujeto} fue de {pct:.2f}% frente a COK {cok:.2f}%: {estado}."

    criterio = f"{sigla} > COK ({cok:.2f}%)" if cok is not None else f"{sigla} > COK"
    return _ratio_division(
        grupo="RENTABILIDAD",
        nombre=nombre,
        sigla=sigla,
        formula=formula,
        numerador=numerador,
        denominador=denominador,
        calculo=calculo,
        criterio_optimo=criterio,
        faltante_den=faltante_den,
        es_porcentaje=True,
        evaluador_optimo=_eval,
        interpretador=_interp,
    )


def calcular_ratios_financieros(
    paquete: PaqueteEstadosFinancieros,
    *,
    cok_porcentaje: Decimal | int | str | None = None,
    impuesto_renta: Decimal | int | str | None = None,
) -> ReporteRatios:
    """Calcula la tabla de clasificación y los 18 ratios financieros según Reglas 13 y 14."""
    bf = paquete.balance_final
    egp = paquete.egp
    clasificacion, supuestos = clasificar_cuentas_para_ratios(bf)

    cok: Decimal | None = None
    if cok_porcentaje is not None and str(cok_porcentaje).strip() != "":
        cok = _redondear(Decimal(str(cok_porcentaje)))
    else:
        supuestos.append(
            Supuesto(
                categoria=CategoriaSupuesto.RATIOS_NOTA,
                referencia="COK",
                descripcion="COK no dado: no se puede comparar la rentabilidad contra el costo de oportunidad.",
            )
        )

    mapa_act = {l.cuenta_codigo: l.monto for l in bf.activos}
    mapa_pas = {l.cuenta_codigo: l.monto for l in bf.pasivos}
    mapa_pat = {l.cuenta_codigo: l.monto for l in bf.patrimonio}

    v = egp.total_ingresos  # cuenta 70
    cv = egp.costo_ventas  # cuenta 69
    gf = egp.gastos_financieros  # cuenta 67
    e_final = mapa_act.get("20", Decimal("0.00"))
    si_20 = sum((s.monto for s in paquete.saldos_iniciales if s.cuenta_codigo == "20"), Decimal("0.00"))
    inv_promedio = _redondear((si_20 + e_final) / Decimal("2"))

    ef = mapa_act.get("10", Decimal("0.00"))
    cxc = sum((mapa_act.get(c, Decimal("0.00")) for c in CUENTAS_CXC), Decimal("0.00"))
    cxp = sum((mapa_pas.get(c, Decimal("0.00")) for c in CUENTAS_CXP), Decimal("0.00"))
    k = mapa_pat.get("50", Decimal("0.00"))

    uai = egp.utilidad_del_ejercicio
    if impuesto_renta is not None and str(impuesto_renta).strip() != "":
        ir = _redondear(Decimal(str(impuesto_renta)))
        udi = uai - ir
    elif paquete.tasa_ir_porcentaje is not None:
        ir = paquete.impuesto_renta_calculado
        udi = uai - ir
        supuestos.append(
            Supuesto(
                categoria=CategoriaSupuesto.RATIOS_NOTA,
                referencia="UDI",
                descripcion=(
                    f"Impuesto a la renta ({paquete.tasa_ir_porcentaje}%): S/ {ir:.2f}; "
                    f"UDI = S/ {udi:.2f}."
                ),
            )
        )
    else:
        udi = uai
        supuestos.append(
            Supuesto(
                categoria=CategoriaSupuesto.RATIOS_NOTA,
                referencia="UDI",
                descripcion="No hay impuesto a la renta en el caso; UDI = UAI (utilidad del ejercicio del EGP).",
            )
        )
    uaiei = uai + gf

    ac = clasificacion.ac
    anc = clasificacion.anc
    at = clasificacion.at_ratios
    pc = clasificacion.pc
    pt = clasificacion.pt
    patrimonio = clasificacion.patrimonio

    ratios: list[ResultadoRatio] = []

    # 1. LIQUIDEZ
    ratios.append(
        _ratio_division(
            grupo="LIQUIDEZ",
            nombre="Razón Circulante (RC)",
            sigla="RC",
            formula="AC / PC",
            numerador=ac,
            denominador=pc,
            calculo=f"{ac:.2f} / {pc:.2f}",
            criterio_optimo="1,5 < RC < 2,0",
            faltante_den="Pasivo Circulante (PC = 0)",
            evaluador_optimo=lambda val, _: Decimal("1.50") < val < Decimal("2.00"),
            interpretador=lambda val, _, ok: (
                f"Por cada S/ 1.00 de deuda a corto plazo se tienen S/ {val:.2f} de activo circulante "
                f"({'en rango óptimo' if ok else 'fuera del rango óptimo 1.5–2.0'})."
            ),
        )
    )
    ratios.append(
        _ratio_division(
            grupo="LIQUIDEZ",
            nombre="Razón o Prueba Ácida (PA)",
            sigla="PA",
            formula="(AC − E) / PC",
            numerador=ac - e_final,
            denominador=pc,
            calculo=f"({ac:.2f} − {e_final:.2f}) / {pc:.2f}",
            criterio_optimo="PA ≈ 1 (cercano a 1)",
            faltante_den="Pasivo Circulante (PC = 0)",
            evaluador_optimo=lambda val, _: Decimal("0.85") <= val <= Decimal("1.15"),
            interpretador=lambda val, _, ok: (
                f"Sin depender de existencias (20), se dispone de S/ {val:.2f} por cada S/ 1.00 de PC "
                f"({'cercano a 1' if ok else 'alejado de 1'})."
            ),
        )
    )
    ratios.append(
        _ratio_division(
            grupo="LIQUIDEZ",
            nombre="Razón de Efectivo (REf)",
            sigla="REf",
            formula="Ef / PC",
            numerador=ef,
            denominador=pc,
            calculo=f"{ef:.2f} / {pc:.2f}",
            criterio_optimo="≈ 0,6 (cercano a 0,6)",
            faltante_den="Pasivo Circulante (PC = 0)",
            evaluador_optimo=lambda val, _: Decimal("0.45") <= val <= Decimal("0.75"),
            interpretador=lambda val, _, ok: (
                f"El efectivo (10) cubre S/ {val:.2f} por cada S/ 1.00 de deuda circulante "
                f"({'cercano a 0.6' if ok else 'distinto de 0.6'})."
            ),
        )
    )
    kt = _redondear(ac - pc)
    ratios.append(
        ResultadoRatio(
            grupo="LIQUIDEZ",
            nombre="Capital de Trabajo (KT)",
            sigla="KT",
            formula="AC − PC",
            calculo=f"{ac:.2f} − {pc:.2f}",
            aplica=True,
            resultado=kt,
            resultado_texto=f"S/ {kt:,.2f}",
            criterio_optimo="KT > 0",
            cumple_optimo=(kt > Decimal("0.00")),
            interpretacion=(
                f"El excedente de activo circulante sobre pasivo circulante es {_fmt(kt)} "
                f"({'positivo, cumple' if kt > 0 else 'no positivo, no cumple'})."
            ),
        )
    )

    # 2. SOLIDEZ
    ratios.append(
        _ratio_division(
            grupo="SOLIDEZ",
            nombre="Razón de endeudamiento (RE)",
            sigla="RE",
            formula="PT / AT",
            numerador=pt,
            denominador=at,
            calculo=f"{pt:.2f} / {at:.2f}",
            criterio_optimo="0,4 < RE < 0,6",
            faltante_den="Activo Total Ratios (AT = 0)",
            evaluador_optimo=lambda val, _: Decimal("0.40") < val < Decimal("0.60"),
            interpretador=lambda val, _, ok: (
                f"El {val * 100:.2f}% del activo total está financiado por terceros "
                f"({'en rango óptimo' if ok else 'fuera del rango 0.4–0.6'})."
            ),
        )
    )
    ratios.append(
        _ratio_division(
            grupo="SOLIDEZ",
            nombre="Endeudamiento sobre el Patrimonio (ESPA)",
            sigla="ESPA",
            formula="PT / Patrimonio",
            numerador=pt,
            denominador=patrimonio,
            calculo=f"{pt:.2f} / {patrimonio:.2f}",
            criterio_optimo="ESPA < 0,3",
            faltante_den="Patrimonio (50–59 = 0)",
            evaluador_optimo=lambda val, _: val < Decimal("0.30"),
            interpretador=lambda val, _, ok: (
                f"Por cada S/ 1.00 de patrimonio, se adeudan S/ {val:.2f} "
                f"({'cumple < 0.3' if ok else 'supera 0.3, no cumple'})."
            ),
        )
    )

    # 3. SOLVENCIA
    ratios.append(
        _ratio_division(
            grupo="SOLVENCIA",
            nombre="Razón de Gastos Financieros sobre ventas (RGFSV)",
            sigla="RGFSV",
            formula="GF / V",
            numerador=gf,
            denominador=v,
            calculo=f"{gf:.2f} / {v:.2f}",
            criterio_optimo="RGFSV < 0,04",
            faltante_num="Gastos financieros (67)",
            faltante_den="Ventas (70)",
            evaluador_optimo=lambda val, _: val < Decimal("0.04"),
            interpretador=lambda val, _, ok: (
                f"Los gastos financieros representan {val * 100:.2f}% de las ventas "
                f"({'menor al 4%, cumple' if ok else 'mayor o igual al 4%, no cumple'})."
            ),
        )
    )
    ratios.append(
        _ratio_division(
            grupo="SOLVENCIA",
            nombre="Cobertura de Gastos Financieros (CGF)",
            sigla="CGF",
            formula="UAIEI / GF",
            numerador=uaiei,
            denominador=gf,
            calculo=f"{uaiei:.2f} / {gf:.2f}",
            criterio_optimo="Lo más alto posible",
            faltante_den="Gastos financieros (67)",
            evaluador_optimo=lambda val, _: val > Decimal("1.00"),
            interpretador=lambda val, _, ok: (
                f"La utilidad operativa cubre {val:.2f} veces los gastos financieros "
                f"({'cobertura positiva' if ok else 'cobertura insuficiente'})."
            ),
        )
    )

    # 4. ACTIVIDAD
    ri_res = _ratio_division(
        grupo="ACTIVIDAD",
        nombre="Rotación de Inventarios (RI)",
        sigla="RI",
        formula="CV / Inventario promedio",
        numerador=cv,
        denominador=inv_promedio,
        calculo=f"{cv:.2f} / {inv_promedio:.2f}",
        criterio_optimo="Lo más alto posible",
        faltante_num="Costo de ventas (69)",
        faltante_den="Inventario promedio (20)",
        evaluador_optimo=lambda val, _: val > Decimal("0.00"),
        interpretador=lambda val, _, __: f"El inventario rotó {val:.2f} veces en el periodo.",
    )
    ratios.append(ri_res)
    if ri_res.aplica and ri_res.resultado is not None and ri_res.resultado > Decimal("0.00"):
        dri = _redondear(DIAS_ANIO / ri_res.resultado)
        ratios.append(
            ResultadoRatio(
                grupo="ACTIVIDAD",
                nombre="Días de rotación de inventarios (DRI)",
                sigla="DRI",
                formula="365 / RI",
                calculo=f"365 / {ri_res.resultado:.2f}",
                aplica=True,
                resultado=dri,
                resultado_texto=f"{dri:.2f} días",
                criterio_optimo="Bajo",
                cumple_optimo=(dri <= Decimal("90.00")),
                interpretacion=f"Las existencias permanecen en promedio {dri:.2f} días antes de venderse.",
            )
        )
    else:
        ratios.append(
            _no_aplica(
                "ACTIVIDAD",
                "Días de rotación de inventarios (DRI)",
                "DRI",
                "365 / RI",
                "Bajo",
                "Rotación de Inventarios (RI)",
            )
        )

    rcxc_res = _ratio_division(
        grupo="ACTIVIDAD",
        nombre="Rotación de Cuentas por Cobrar (RCxC)",
        sigla="RCxC",
        formula="V / CxC",
        numerador=v,
        denominador=cxc,
        calculo=f"{v:.2f} / {cxc:.2f}",
        criterio_optimo="Lo más alto posible",
        faltante_num="Ventas (70)",
        faltante_den="Cuentas por cobrar (12,13,14,16)",
        evaluador_optimo=lambda val, _: val > Decimal("0.00"),
        interpretador=lambda val, _, __: f"Las cuentas por cobrar rotaron {val:.2f} veces.",
    )
    ratios.append(rcxc_res)
    if rcxc_res.aplica and rcxc_res.resultado is not None and rcxc_res.resultado > Decimal("0.00"):
        drcxc = _redondear(DIAS_ANIO / rcxc_res.resultado)
        ok_cxc = drcxc <= Decimal("60.00")
        ratios.append(
            ResultadoRatio(
                grupo="ACTIVIDAD",
                nombre="Días de rotación de CxC (DRCxC)",
                sigla="DRCxC",
                formula="365 / RCxC",
                calculo=f"365 / {rcxc_res.resultado:.2f}",
                aplica=True,
                resultado=drcxc,
                resultado_texto=f"{drcxc:.2f} días",
                criterio_optimo="A lo más 60 días",
                cumple_optimo=ok_cxc,
                interpretacion=(
                    f"Las ventas se cobraron en promedio cada {drcxc:.2f} días "
                    f"({'cumple ≤ 60 días' if ok_cxc else 'supera 60 días, no cumple'})."
                ),
            )
        )
    else:
        ratios.append(
            _no_aplica(
                "ACTIVIDAD",
                "Días de rotación de CxC (DRCxC)",
                "DRCxC",
                "365 / RCxC",
                "A lo más 60 días",
                "Cuentas por cobrar / Ventas",
            )
        )

    rcxp_res = _ratio_division(
        grupo="ACTIVIDAD",
        nombre="Rotación de Cuentas por Pagar (RCxP)",
        sigla="RCxP",
        formula="CV / CxP",
        numerador=cv,
        denominador=cxp,
        calculo=f"{cv:.2f} / {cxp:.2f}",
        criterio_optimo="Lo más bajo posible",
        faltante_num="Costo de ventas (69)",
        faltante_den="Cuentas por pagar (42,43,44,46)",
        evaluador_optimo=lambda val, _: val > Decimal("0.00"),
        interpretador=lambda val, _, __: f"Las cuentas por pagar rotaron {val:.2f} veces.",
    )
    ratios.append(rcxp_res)
    if rcxp_res.aplica and rcxp_res.resultado is not None and rcxp_res.resultado > Decimal("0.00"):
        drcxp = _redondear(DIAS_ANIO / rcxp_res.resultado)
        ok_cxp = drcxp <= Decimal("90.00")
        ratios.append(
            ResultadoRatio(
                grupo="ACTIVIDAD",
                nombre="Días de rotación de CxP (DRCxP)",
                sigla="DRCxP",
                formula="365 / RCxP",
                calculo=f"365 / {rcxp_res.resultado:.2f}",
                aplica=True,
                resultado=drcxp,
                resultado_texto=f"{drcxp:.2f} días",
                criterio_optimo="A lo más 90 días",
                cumple_optimo=ok_cxp,
                interpretacion=(
                    f"Se pagó a proveedores en promedio cada {drcxp:.2f} días "
                    f"({'cumple ≤ 90 días' if ok_cxp else 'supera 90 días, no cumple'})."
                ),
            )
        )
    else:
        ratios.append(
            _no_aplica(
                "ACTIVIDAD",
                "Días de rotación de CxP (DRCxP)",
                "DRCxP",
                "365 / RCxP",
                "A lo más 90 días",
                "Cuentas por pagar / Costo de ventas",
            )
        )

    ratios.append(
        _ratio_division(
            grupo="ACTIVIDAD",
            nombre="Rotación de Activos Totales (RTA)",
            sigla="RTA",
            formula="V / AT",
            numerador=v,
            denominador=at,
            calculo=f"{v:.2f} / {at:.2f}",
            criterio_optimo="Lo más alto posible",
            faltante_num="Ventas (70)",
            faltante_den="Activo Total Ratios (AT = 0)",
            evaluador_optimo=lambda val, _: val >= Decimal("1.00"),
            interpretador=lambda val, _, __: f"Cada S/ 1.00 de activo total generó S/ {val:.2f} en ventas.",
        )
    )

    # 5. RENTABILIDAD
    ratios.append(
        _evaluar_rentabilidad(
            nombre="Margen de Utilidad (MU)",
            sigla="MU",
            formula="UDI / V",
            numerador=udi,
            denominador=v,
            calculo=f"{udi:.2f} / {v:.2f}",
            faltante_den="Ventas (70)",
            cok=cok,
            sujeto="El margen neto sobre ventas",
        )
    )
    ratios.append(
        _evaluar_rentabilidad(
            nombre="Rendimiento sobre los Activos (ROA)",
            sigla="ROA",
            formula="UDI / A",
            numerador=udi,
            denominador=at,
            calculo=f"{udi:.2f} / {at:.2f}",
            faltante_den="Activo Total Ratios (AT = 0)",
            cok=cok,
            sujeto="El rendimiento sobre los activos (ROA)",
        )
    )
    ratios.append(
        _evaluar_rentabilidad(
            nombre="Rendimiento sobre el Capital (ROK)",
            sigla="ROK",
            formula="UDI / K",
            numerador=udi,
            denominador=k,
            calculo=f"{udi:.2f} / {k:.2f}",
            faltante_den="Capital (cuenta 50)",
            cok=cok,
            sujeto="El rendimiento sobre el capital (ROK)",
        )
    )

    return ReporteRatios(
        clasificacion=clasificacion,
        ratios=ratios,
        cok_porcentaje=cok,
        supuestos_ratios=supuestos,
    )
