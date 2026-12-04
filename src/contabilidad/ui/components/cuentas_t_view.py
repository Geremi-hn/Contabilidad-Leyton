"""Componente visual para renderizar Cuentas T clásicas con movimientos nuevos en naranja."""

from __future__ import annotations

import html

import streamlit as st

from contabilidad.engine.t_accounts import CuentaT, MovimientoCuentaT


def _render_celda_mov(mov: MovimientoCuentaT | None, lado: str) -> str:
    cls_ref = "t-ref-d" if lado == "D" else "t-ref-h"
    cls_amt = "t-amt-d" if lado == "D" else "t-amt-h"
    if mov is None:
        return f'<td class="{cls_ref}"></td><td class="{cls_amt}"></td>'

    ref_visual = mov.referencia.removesuffix(" *").strip()
    cls_extra = " pcge-t-draft" if mov.es_borrador else ""
    ref_html = html.escape(ref_visual)
    monto_html = f"{mov.monto:,.2f}"
    return (
        f'<td class="{cls_ref}{cls_extra}">{ref_html}</td>'
        f'<td class="{cls_amt}{cls_extra}">{monto_html}</td>'
    )


def _texto_saldo(cuenta: CuentaT) -> str:
    if cuenta.lado_saldo == "DEUDOR":
        return f"Saldo: {cuenta.saldo_final:,.2f} D"
    if cuenta.lado_saldo == "ACREEDOR":
        return f"Saldo: {cuenta.saldo_final:,.2f} A"
    return "Saldo: 0.00"


def _render_tarjeta_cuenta_t(cuenta: CuentaT) -> str:
    titulo = html.escape(f"{cuenta.cuenta_codigo} · {cuenta.cuenta_nombre}")
    max_filas = max(len(cuenta.debe), len(cuenta.haber), 1)
    filas_html: list[str] = []
    for i in range(max_filas):
        mov_d = cuenta.debe[i] if i < len(cuenta.debe) else None
        mov_h = cuenta.haber[i] if i < len(cuenta.haber) else None
        filas_html.append(
            f"<tr>{_render_celda_mov(mov_d, 'D')}{_render_celda_mov(mov_h, 'H')}</tr>"
        )

    tot_d = f"{cuenta.total_debe:,.2f}"
    tot_h = f"{cuenta.total_haber:,.2f}"
    saldo = html.escape(_texto_saldo(cuenta))

    return (
        '<div class="pcge-t-card">'
        f'<div class="pcge-t-head">{titulo}</div>'
        '<table class="pcge-t-body"><tbody>'
        f'{"".join(filas_html)}'
        '<tr class="pcge-t-subtotals">'
        f'<td colspan="2" class="t-sub-d">{tot_d}</td>'
        f'<td colspan="2" class="t-sub-h">{tot_h}</td>'
        "</tr>"
        "</tbody></table>"
        f'<div class="pcge-t-saldo">{saldo}</div>'
        "</div>"
    )


def render_cuentas_t(
    cuentas_t: list[CuentaT],
    cuentas_filtro: set[str] | None = None,
) -> None:
    """Dibuja las Cuentas T en rejilla clásica de dos columnas con movimientos en naranja."""
    visibles = [
        c for c in cuentas_t if cuentas_filtro is None or c.cuenta_codigo in cuentas_filtro
    ]
    if not visibles:
        st.info("Aún no hay movimientos en Cuentas T para mostrar.")
        return

    tarjetas = "".join(_render_tarjeta_cuenta_t(c) for c in visibles)
    st.markdown(
        f'<div class="pcge-t-panel"><div class="pcge-t-grid">{tarjetas}</div></div>',
        unsafe_allow_html=True,
    )
