"""Vista 3: Generación manual y tablero dinámico de Estados Financieros, Flujo y Ratios."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
import html
import logging
import re
import streamlit as st

from contabilidad.domain.exceptions import ContabilidadError, PermisoDenegado
from contabilidad.domain.moneda import TipoCambio, convertir_desde_pen
from contabilidad.engine.cashflow import EstadoFlujoEfectivo, SeccionFlujo
from contabilidad.engine.ratios import ReporteRatios, calcular_ratios_financieros
from contabilidad.engine.statements import EstadoGananciasPerdidas
from contabilidad.ui.background import (
    calcular_huella_reportes,
    obtener_excel_bytes,
    obtener_pdf_bytes,
    precargar_exportaciones,
)
from contabilidad.ui.components.cuentas_t_view import render_cuentas_t
from contabilidad.ui.sesion_usuario import obtener_actor
from contabilidad.ui.state import SesionCaso
from contabilidad.ui.tipo_cambio_ui import render_aviso_equivalente, render_selector_equivalente
from contabilidad.ui.theme import (
    render_kpi_cards,
    render_stepper,
    render_tabla_balance_html,
)

_GRUPOS_RATIOS = ["LIQUIDEZ", "SOLIDEZ", "SOLVENCIA", "ACTIVIDAD", "RENTABILIDAD"]


def _fmt_fin(monto: Decimal) -> str:
    return f"{monto:,.2f}" if monto >= Decimal("0.00") else f"({abs(monto):,.2f})"


def _eq(monto: Decimal, tc: TipoCambio | None, parentesis: bool = False) -> str:
    """Celda de equivalente; cadena vacía sin tipo de cambio (el HTML de 'Solo PEN' no cambia)."""
    if tc is None:
        return ""
    valor = convertir_desde_pen(monto, tc.tasa)
    return f'<td class="num">{f"({valor:,.2f})" if parentesis else _fmt_fin(valor)}</td>'


def _th_eq(tc: TipoCambio | None) -> str:
    return "" if tc is None else f"<th class='num'>Equivalente {html.escape(tc.moneda)}</th>"


def _render_egp_html(egp: EstadoGananciasPerdidas, tipo_cambio: TipoCambio | None = None) -> None:
    tc = tipo_cambio
    filas: list[str] = []
    for l in egp.ingresos:
        filas.append(
            f'<tr><td>{html.escape(f"{l.cuenta_codigo} {l.cuenta_nombre}")}</td>'
            f'<td class="num">{_fmt_fin(l.monto)}</td>{_eq(l.monto, tc)}</tr>'
        )
    if egp.costo_ventas > Decimal("0.00"):
        filas.append(
            f'<tr><td>69 Costo de ventas</td><td class="num">({egp.costo_ventas:,.2f})</td>'
            f'{_eq(egp.costo_ventas, tc, True)}</tr>'
        )
    filas.append(
        f'<tr class="sub-row"><td>Utilidad bruta</td><td class="num">{_fmt_fin(egp.utilidad_bruta)}</td>'
        f'{_eq(egp.utilidad_bruta, tc)}</tr>'
    )

    gastos_sin_69 = [g for g in egp.gastos if g.cuenta_codigo != "69"]
    total_sin_69 = sum((g.monto for g in gastos_sin_69), Decimal("0.00"))
    for g in gastos_sin_69:
        filas.append(
            f'<tr><td>{html.escape(f"{g.cuenta_codigo} {g.cuenta_nombre}")}</td>'
            f'<td class="num">({g.monto:,.2f})</td>{_eq(g.monto, tc, True)}</tr>'
        )
    filas.append(
        f'<tr class="sub-row"><td>Total gastos (sin 69)</td><td class="num">({total_sin_69:,.2f})</td>'
        f'{_eq(total_sin_69, tc, True)}</tr>'
    )
    etiq = "UTILIDAD" if egp.utilidad_del_ejercicio >= Decimal("0.00") else "PÉRDIDA"
    filas.append(
        f'<tr class="grand-row"><td>Resultado del ejercicio: {etiq}</td>'
        f'<td class="num">{_fmt_fin(egp.utilidad_del_ejercicio)}</td>{_eq(egp.utilidad_del_ejercicio, tc)}</tr>'
    )

    st.markdown(
        '<div class="pcge-fin-wrap"><table class="pcge-fin-table">'
        f"<thead><tr><th>Concepto</th><th class='num'>Importe (S/)</th>{_th_eq(tc)}</tr></thead>"
        f"<tbody>{''.join(filas)}</tbody>"
        "</table></div>",
        unsafe_allow_html=True,
    )


def _render_flujo_html(flujo: EstadoFlujoEfectivo, tipo_cambio: TipoCambio | None = None) -> None:
    tc = tipo_cambio
    span = 3 if tc is None else 4
    filas: list[str] = [
        f'<tr class="sub-row"><td>SALDO INICIAL DE CAJA</td><td class="cen">SI</td>'
        f'<td class="num">{flujo.saldo_inicial:,.2f}</td>{_eq(flujo.saldo_inicial, tc)}</tr>'
    ]

    def _bloque(sec: SeccionFlujo, label_saldo: str) -> None:
        filas.append(
            f'<tr class="sec-head"><td colspan="{span}">{html.escape(sec.nombre)}</td></tr>'
        )
        if sec.sin_movimiento:
            filas.append(
                '<tr><td colspan="2"><i>Sin movimiento</i></td><td class="num">0.00</td>'
                f'{_eq(Decimal("0.00"), tc)}</tr>'
            )
        else:
            for e in sec.entradas:
                filas.append(
                    f'<tr><td>{html.escape(e.descripcion)}</td>'
                    f'<td class="cen">{html.escape(e.referencia)}</td>'
                    f'<td class="num">{_fmt_fin(e.monto)}</td>{_eq(e.monto, tc)}</tr>'
                )
            for s in sec.salidas:
                filas.append(
                    f'<tr><td>{html.escape(s.descripcion)}</td>'
                    f'<td class="cen">{html.escape(s.referencia)}</td>'
                    f'<td class="num">{_fmt_fin(s.monto)}</td>{_eq(s.monto, tc)}</tr>'
                )
        filas.append(
            f'<tr class="sub-row"><td colspan="2">{html.escape(label_saldo)}</td>'
            f'<td class="num">{_fmt_fin(sec.saldo)}</td>{_eq(sec.saldo, tc)}</tr>'
        )

    _bloque(flujo.operacion, "Saldo de Caja de Operación")
    _bloque(flujo.inversion, "Saldo de Caja de Inversión")
    _bloque(flujo.financiamiento, "Saldo de Caja de Financiamiento")
    filas.append(
        f'<tr class="grand-row"><td colspan="2">SALDO FINAL DE CAJA</td>'
        f'<td class="num">{flujo.saldo_final:,.2f}</td>{_eq(flujo.saldo_final, tc)}</tr>'
    )

    st.markdown(
        '<div class="pcge-fin-wrap"><table class="pcge-fin-table">'
        f"<thead><tr><th>Concepto</th><th class='cen'>Ref.</th><th class='num'>Importe (S/)</th>{_th_eq(tc)}</tr></thead>"
        f"<tbody>{''.join(filas)}</tbody>"
        "</table></div>",
        unsafe_allow_html=True,
    )


def _render_ratios_html(reporte: ReporteRatios) -> None:
    st.subheader("Clasificación de cuentas para Ratios")
    filas_cls: list[str] = []
    for f in reporte.clasificacion.filas:
        det = "; ".join(f.cuentas_detalle) if f.cuentas_detalle else "—"
        cls_r = ' class="sub-row"' if "Total" in f.grupo else ""
        filas_cls.append(
            f"<tr{cls_r}><td>{html.escape(f.grupo)}</td>"
            f"<td>{html.escape(det)}</td>"
            f'<td class="num">{f.total:,.2f}</td></tr>'
        )
    st.markdown(
        '<div class="pcge-fin-wrap"><table class="pcge-fin-table">'
        "<thead><tr><th>Grupo</th><th>Detalle de cuentas</th><th class='num'>Total (S/)</th></tr></thead>"
        f"<tbody>{''.join(filas_cls)}</tbody>"
        "</table></div>",
        unsafe_allow_html=True,
    )

    for grupo in _GRUPOS_RATIOS:
        st.markdown(f"**{grupo.title()}**")
        filas_g: list[str] = []
        for r in reporte.por_grupo(grupo):
            if r.cumple_optimo is True:
                pill = '<span class="pcge-pill pcge-pill-ok">Cumple</span>'
            elif r.cumple_optimo is False:
                pill = '<span class="pcge-pill pcge-pill-no">No cumple</span>'
            else:
                pill = '<span class="pcge-pill pcge-pill-na">—</span>'
            filas_g.append(
                "<tr>"
                f"<td><b>{html.escape(r.nombre)}</b></td>"
                f"<td>{html.escape(r.formula)}</td>"
                f"<td>{html.escape(r.calculo)}</td>"
                f"<td><b>{html.escape(r.resultado_texto)}</b></td>"
                f"<td>{html.escape(r.criterio_optimo)}</td>"
                f'<td class="cen">{pill}</td>'
                f"<td>{html.escape(r.interpretacion)}</td>"
                "</tr>"
            )
        st.markdown(
            '<div class="pcge-fin-wrap"><table class="pcge-fin-table">'
            "<thead><tr><th>Ratio</th><th>Fórmula</th><th>Cálculo</th><th>Resultado</th>"
            "<th>Óptimo</th><th class='cen'>Estado</th><th>Interpretación</th></tr></thead>"
            f"<tbody>{''.join(filas_g)}</tbody>"
            "</table></div>",
            unsafe_allow_html=True,
        )


def render_vista_estados() -> None:
    """Renderiza el Paso 3: generación manual y centro completo de reportes."""
    sesion: SesionCaso | None = st.session_state.get("sesion_caso")
    render_stepper(
        paso_activo=3,
        balance_ok=bool(sesion and (sesion.balance_inicial_finalizado or sesion.saldos_iniciales)),
        ops_confirmadas=sesion.total_confirmadas if sesion else 0,
        estados_listos=bool(sesion and sesion.estados_generados),
        titulo_sub=sesion.titulo if sesion else "Estados y Ratios",
    )

    if sesion is None or not sesion.items:
        st.info("Primero arma tu Balance Inicial e ingresa al menos una operación.")
        b1, b2, _ = st.columns([1.2, 1.2, 2.0])
        if b1.button("Ir a Paso 1: Balance Inicial", key="btn_est_ir_1", width="stretch"):
            st.session_state["navegar_a"] = "ingreso"
            st.rerun()
        if b2.button("Ir a Paso 2: Operaciones", key="btn_est_ir_2", width="stretch"):
            st.session_state["navegar_a"] = "confirmacion"
            st.rerun()
        return

    if sesion.total_confirmadas < sesion.total_m:
        pendientes = sesion.total_m - sesion.total_confirmadas
        st.warning(
            f"Faltan confirmar **{pendientes}** operaciones (confirmadas {sesion.total_confirmadas} de {sesion.total_m}) "
            "antes de emitir los estados finales."
        )
        if st.button("← Volver a Operaciones para confirmar", key="btn_est_volver_op"):
            st.session_state["navegar_a"] = "confirmacion"
            st.rerun()
        return

    # Generación manual explícita solicitada por el usuario
    if not sesion.estados_generados:
        with st.container(border=True):
            st.subheader("Todo confirmado — Listo para generar tus resultados")
            st.markdown(
                f"- **Balance Inicial:** {len(sesion.saldos_iniciales)} cuentas\n"
                f"- **Operaciones confirmadas:** {sesion.total_confirmadas} asientos\n"
                f"- **Fecha de cierre:** {sesion.fecha_caso}"
            )
            if st.button(
                "Generar Balance Final, EGP, Flujo de Efectivo y Ratios",
                type="primary",
                key="btn_generar_estados_manual",
                width="stretch",
            ):
                sesion.estados_generados = True
                st.rerun()
        return

    cok_inicial = "" if sesion.cok_porcentaje is None else str(sesion.cok_porcentaje)
    col_cok, col_dl1, col_dl2 = st.columns([1.1, 1.3, 1.5])
    cok_input = col_cok.text_input(
        "COK % anual (opcional)",
        value=cok_inicial,
        key="input_cok_estados_unificado",
        placeholder="Ej.: 15",
    )

    col_eq, _col_eq_libre = st.columns([1.1, 2.8])
    with col_eq:
        tipo_cambio = render_selector_equivalente()

    huella = calcular_huella_reportes(sesion, cok_input)
    cache_rep = st.session_state.get("_cache_reportes_pcge")
    try:
        if isinstance(cache_rep, tuple) and len(cache_rep) == 3 and cache_rep[0] == huella:
            _, paquete, reporte_ratios = cache_rep
        else:
            paquete = sesion.generar_paquete_estados()
            reporte_ratios = calcular_ratios_financieros(
                paquete,
                cok_porcentaje=cok_input.strip() or None,
            )
            st.session_state["_cache_reportes_pcge"] = (huella, paquete, reporte_ratios)
            st.session_state.pop("_aviso_historial", None)
            from contabilidad.ui.views.historial_view import guardar_sesion_en_historial

            try:
                guardar_sesion_en_historial(
                    sesion,
                    activo_final=paquete.balance_final.total_activo,
                    resultado_ejercicio=paquete.egp.utilidad_del_ejercicio,
                    actor=obtener_actor(),
                )
            except PermisoDenegado as err:
                st.session_state["_aviso_historial"] = (huella, f"No se guardó en el historial: {err}")
            except Exception as err:  # no se silencia: se registra y se avisa al usuario
                logging.getLogger(__name__).exception("Error al guardar el ejercicio en el historial")
                st.session_state["_aviso_historial"] = (
                    huella,
                    f"No se pudo guardar el ejercicio en el historial: {err}",
                )
        aviso = st.session_state.get("_aviso_historial")
        if aviso and aviso[0] == huella:
            st.warning(aviso[1])
        precargar_exportaciones(huella, paquete, reporte_ratios, tipo_cambio)
    except (ContabilidadError, ValueError, InvalidOperation) as err:
        st.error(f"Error al generar los estados financieros: {err}")
        return

    base_nombre = re.sub(r"[^a-zA-Z0-9_-]+", "_", sesion.titulo).strip("_") or "contabilidad"
    col_dl1.write("")
    col_dl1.download_button(
        label="Exportar a Excel (.xlsx)",
        data=lambda: obtener_excel_bytes(huella, paquete, reporte_ratios, tipo_cambio),
        file_name=base_nombre + ".xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        key="btn_exportar_excel_estados",
        on_click="ignore",
        width="stretch",
    )
    col_dl2.write("")
    col_dl2.download_button(
        label="Descargar Informe PDF (solución completa)",
        data=lambda: obtener_pdf_bytes(huella, paquete, reporte_ratios, tipo_cambio),
        file_name=base_nombre + "_solucion.pdf",
        mime="application/pdf",
        type="primary",
        key="btn_exportar_pdf_estados",
        on_click="ignore",
        width="stretch",
    )

    # KPI Cards dinámicas superiores
    res_egp = paquete.egp.utilidad_del_ejercicio
    rc_ratio = reporte_ratios.obtener("RC")
    render_kpi_cards(
        [
            (
                "Activo Total Final",
                f"S/ {paquete.balance_final.total_activo:,.2f}",
                f"Pasivo + Pt: S/ {paquete.balance_final.total_pasivo + paquete.balance_final.total_patrimonio:,.2f}",
                "ok",
            ),
            (
                "Resultado del Ejercicio",
                f"S/ {res_egp:,.2f}",
                "Utilidad" if res_egp >= Decimal("0.00") else "Pérdida",
                "ok" if res_egp >= Decimal("0.00") else "warn",
            ),
            (
                "Saldo Final de Caja (10)",
                f"S/ {paquete.flujo_efectivo.saldo_final:,.2f}",
                f"Operación: S/ {paquete.flujo_efectivo.operacion.saldo:,.2f}",
                "base",
            ),
            (
                "Razón Circulante (Liquidez)",
                rc_ratio.resultado_texto,
                "Óptimo: 1,5 < RC < 2,0",
                "ok" if rc_ratio.cumple_optimo else "warn",
            ),
        ]
    )

    if tipo_cambio is not None:
        render_aviso_equivalente(
            tipo_cambio,
            [
                ("Activo total final", paquete.balance_final.total_activo),
                ("Resultado del ejercicio", res_egp),
                ("Saldo final de caja", paquete.flujo_efectivo.saldo_final),
            ],
        )

    tabs = st.tabs(
        [
            "Balance Final",
            "Estado de Ganancias y Pérdidas",
            "Flujo de Efectivo",
            "Ratios Financieros",
            "Libro Mayor (Cuentas T)",
            "Asientos y Balance Inicial",
            "Respuestas y Verificación",
        ]
    )

    with tabs[0]:
        st.subheader(f"Balance Final{' al ' + sesion.fecha_caso if sesion.fecha_caso else ''}")
        render_tabla_balance_html(paquete.balance_final, tipo_cambio)

    with tabs[1]:
        st.subheader(f"Estado de Ganancias y Pérdidas{' (' + sesion.periodo + ')' if sesion.periodo else ''}")
        _render_egp_html(paquete.egp, tipo_cambio)

    with tabs[2]:
        st.subheader(f"Estado de Flujo de Efectivo{' (' + sesion.periodo + ')' if sesion.periodo else ''}")
        _render_flujo_html(paquete.flujo_efectivo, tipo_cambio)

    with tabs[3]:
        _render_ratios_html(reporte_ratios)

    with tabs[4]:
        st.subheader("Libro Mayor (Cuentas T)")
        render_cuentas_t(paquete.libro_mayor.cuentas_t)

    with tabs[5]:
        c_bi, c_diario = st.columns([1.0, 1.3], gap="large")
        with c_bi:
            st.subheader("Balance Inicial")
            render_tabla_balance_html(paquete.balance_inicial)
        with c_diario:
            st.subheader("Asientos de Diario")
            for asiento in paquete.asientos:
                with st.expander(f"Asiento {asiento.referencia} – {asiento.glosa}", expanded=False):
                    filas_a = [
                        (
                            f"<tr><td>{html.escape(l.cuenta_codigo)}</td>"
                            f"<td>{html.escape(l.cuenta_nombre)}</td>"
                            f'<td class="num">{f"{l.debe:,.2f}" if l.debe > 0 else ""}</td>'
                            f'<td class="num">{f"{l.haber:,.2f}" if l.haber > 0 else ""}</td></tr>'
                        )
                        for l in asiento.lineas
                    ]
                    st.markdown(
                        '<div class="pcge-fin-wrap"><table class="pcge-fin-table">'
                        "<thead><tr><th>Cód.</th><th>Cuenta</th><th class='num'>Debe</th><th class='num'>Haber</th></tr></thead>"
                        f"<tbody>{''.join(filas_a)}</tbody></table></div>",
                        unsafe_allow_html=True,
                    )

    with tabs[6]:
        st.subheader("Respuestas y Verificación")
        mapa_bf = {l.cuenta_codigo: l.monto for l in paquete.balance_final.activos}
        inv_20 = mapa_bf.get("20", Decimal("0.00"))
        desv_29 = abs(mapa_bf.get("29", Decimal("0.00")))

        r1, r2, r3 = st.columns(3)
        r1.metric("Costo de Ventas (69)", f"S/ {paquete.egp.costo_ventas:,.2f}")
        r2.metric(
            "Inventario Final (20)",
            f"S/ {inv_20:,.2f}",
            delta=f"Neto 29: S/ {inv_20 - desv_29:,.2f}" if desv_29 else None,
        )
        if paquete.utilidad_despues_impuesto is not None:
            r3.metric(
                "UDI (tras IR)",
                f"S/ {paquete.utilidad_despues_impuesto:,.2f}",
                delta=f"IR: S/ {paquete.impuesto_renta_calculado:,.2f}",
            )
        else:
            r3.metric("Resultado del Ejercicio (UAI)", f"S/ {paquete.egp.utilidad_del_ejercicio:,.2f}")

        if paquete.supuestos:
            with st.expander("Supuestos aplicados al ejercicio", expanded=True):
                for sup in paquete.supuestos:
                    ref = f"[{sup.referencia}] " if sup.referencia else ""
                    st.markdown(f"- **{sup.categoria.value}** {ref}: {sup.descripcion}")

        st.markdown("**Desglose de referencias en el Libro Mayor:**")
        refs_detalle = [
            f"- **{a.referencia}**: cuentas {', '.join(sorted({l.cuenta_codigo for l in a.lineas}))}"
            for a in paquete.asientos
        ]
        st.markdown("\n".join(refs_detalle))

    st.divider()
    st.success(paquete.linea_verificacion)
