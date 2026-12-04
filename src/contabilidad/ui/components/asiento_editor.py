"""Componente de libro diario y edición manual de 3 casilleros (Cuenta, Monto, Debe/Haber)."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
import html
from typing import Any

import streamlit as st

from contabilidad.domain.exceptions import ContabilidadError
from contabilidad.domain.pcge import obtener_catalogo
from contabilidad.engine.accounting import redondear_moneda
from contabilidad.ui.state import (
    ItemOperacionUI,
    ValidacionTabla,
    inferir_actividad_flujo_linea,
    validar_filas_editadas,
)


def _formatear_opcion_fila(idx: int, fila: dict[str, Any]) -> str:
    codigo = str(fila.get("codigo") or "").strip() or "—"
    nombre = str(fila.get("cuenta") or "").strip()
    if not nombre and codigo != "—":
        try:
            nombre = obtener_catalogo().obtener(codigo).nombre
        except ContabilidadError:
            nombre = ""
    debe = float(fila.get("debe") or 0.0)
    haber = float(fila.get("haber") or 0.0)
    if debe > 0:
        detalle_monto = f"Debe {debe:,.2f}"
    elif haber > 0:
        detalle_monto = f"Haber {haber:,.2f}"
    else:
        detalle_monto = "0.00"
    etiqueta_cta = f"{codigo} · {nombre}" if nombre else codigo
    return f"Fila {idx + 1}: {etiqueta_cta} — {detalle_monto}"


def _render_tabla_diario(
    filas: list[dict[str, Any]],
    fila_seleccionada: int | None,
) -> None:
    catalogo = obtener_catalogo()
    filas_html: list[str] = []
    for idx, fila in enumerate(filas):
        codigo = str(fila.get("codigo") or "").strip()
        nombre = str(fila.get("cuenta") or "").strip()
        if not nombre and codigo:
            try:
                nombre = catalogo.obtener(codigo).nombre
            except ContabilidadError:
                nombre = "Cuenta inválida"
        debe = float(fila.get("debe") or 0.0)
        haber = float(fila.get("haber") or 0.0)
        debe_txt = f"{debe:,.2f}" if debe > 0 else ""
        haber_txt = f"{haber:,.2f}" if haber > 0 else ""
        cls_row = ' class="selected"' if fila_seleccionada == idx else ""
        filas_html.append(
            f"<tr{cls_row}>"
            f'<td class="cod">{html.escape(codigo)}</td>'
            f"<td>{html.escape(nombre)}</td>"
            f'<td class="num">{debe_txt}</td>'
            f'<td class="num">{haber_txt}</td>'
            "</tr>"
        )

    if not filas_html:
        filas_html.append(
            '<tr><td colspan="4" style="text-align:center;color:#64748b;padding:0.9rem;">'
            "Sin líneas todavía. Ingresa Cuenta, Monto y Debe/Haber abajo para armar el asiento."
            "</td></tr>"
        )

    tabla_html = (
        '<div class="pcge-journal-wrap">'
        '<table class="pcge-journal-table">'
        "<thead><tr>"
        '<th class="cod">Cuenta</th>'
        "<th>Denominación</th>"
        '<th class="num">Debe</th>'
        '<th class="num">Haber</th>'
        "</tr></thead>"
        f'<tbody>{"".join(filas_html)}</tbody>'
        "</table></div>"
    )
    st.markdown(tabla_html, unsafe_allow_html=True)


def render_asiento_editor(
    item: ItemOperacionUI,
    indice: int,
    glosa_actual: str,
    *,
    editable: bool,
) -> tuple[list[dict[str, Any]], ValidacionTabla]:
    """Muestra la tabla del asiento y el editor manual estricto de 3 casilleros."""
    filas = [dict(f) for f in item.filas_editables]
    rev_key = f"editor_rev_op_{indice}"
    if rev_key not in st.session_state:
        st.session_state[rev_key] = 0

    sel_key = f"fila_sel_op_{indice}"
    pending_sel_key = f"_pending_sel_op_{indice}"
    if pending_sel_key in st.session_state:
        st.session_state[sel_key] = st.session_state.pop(pending_sel_key)

    sel_idx: int | None = None
    if editable and filas:
        idx_guardado = st.session_state.get(sel_key)
        if not isinstance(idx_guardado, int) or idx_guardado < 0 or idx_guardado >= len(filas):
            st.session_state[sel_key] = 0
        sel_idx = st.session_state[sel_key]
    else:
        st.session_state.pop(sel_key, None)

    _render_tabla_diario(filas, sel_idx if editable else None)

    err_key = f"editor_err_op_{indice}"
    if editable:
        st.markdown(
            '<div class="pcge-section-title">Modificar asiento manualmente (Cuenta · Monto · Debe/Haber)</div>',
            unsafe_allow_html=True,
        )

        with st.container(border=True):
            if filas:
                sel_idx = st.selectbox(
                    "Fila a modificar",
                    options=list(range(len(filas))),
                    format_func=lambda i: _formatear_opcion_fila(i, filas[i]),
                    key=sel_key,
                )
                fila_actual = filas[sel_idx]
            else:
                sel_idx = 0
                fila_actual = {"codigo": "", "debe": 0.0, "haber": 0.0}

            codigo_def = str(fila_actual.get("codigo") or "").strip()
            debe_def = float(fila_actual.get("debe") or 0.0)
            haber_def = float(fila_actual.get("haber") or 0.0)
            lado_def = "Haber" if (haber_def > 0 and debe_def == 0) else "Debe"
            monto_def = haber_def if lado_def == "Haber" else debe_def

            rev = st.session_state[rev_key]
            suffix = f"{indice}_{sel_idx}_{rev}"

            # Exactamente 3 casilleros manuales: Cuenta, Monto, Debe/Haber
            c_cta, c_monto, c_lado = st.columns([1.0, 1.25, 1.0])
            cuenta_txt = c_cta.text_input(
                "Cuenta",
                value=codigo_def,
                max_chars=4,
                placeholder="Ej: 10",
                key=f"ed_cta_{suffix}",
            )
            monto_elegido = c_monto.number_input(
                "Monto",
                min_value=0.0,
                value=float(monto_def),
                step=10.0,
                format="%.2f",
                key=f"ed_monto_{suffix}",
            )
            lado_elegido = c_lado.selectbox(
                "Debe / Haber",
                options=["Debe", "Haber"],
                index=0 if lado_def == "Debe" else 1,
                key=f"ed_lado_{suffix}",
            )

            def _construir_fila_manual(explicacion_prev: str = "") -> dict[str, Any] | None:
                cod_limpio = cuenta_txt.strip()
                try:
                    monto_dec = redondear_moneda(monto_elegido)
                except (InvalidOperation, ValueError):
                    st.session_state[err_key] = "El monto ingresado no es válido."
                    return None
                if monto_dec <= Decimal("0.00"):
                    st.session_state[err_key] = "El monto de la línea debe ser mayor a 0.00."
                    return None

                codigos_sim = {str(f.get("codigo") or "").strip() for f in filas if str(f.get("codigo") or "").strip()}
                codigos_sim.add(cod_limpio)
                permitir_59 = codigos_sim == {"59", "58"}
                try:
                    cta = obtener_catalogo().validar_para_asiento(cod_limpio, permitir_59_reserva=permitir_59)
                except ContabilidadError as err:
                    st.session_state[err_key] = str(err)
                    return None

                debe_v = float(monto_dec) if lado_elegido == "Debe" else 0.0
                haber_v = float(monto_dec) if lado_elegido == "Haber" else 0.0
                flujo = inferir_actividad_flujo_linea(
                    cta.codigo,
                    monto_dec if lado_elegido == "Debe" else Decimal("0.00"),
                    monto_dec if lado_elegido == "Haber" else Decimal("0.00"),
                    filas,
                )
                st.session_state.pop(err_key, None)
                return {
                    "codigo": cta.codigo,
                    "cuenta": cta.nombre,
                    "debe": debe_v,
                    "haber": haber_v,
                    "explicacion": explicacion_prev or f"Ajuste manual ({lado_elegido} S/ {monto_dec:,.2f})",
                    "es_igv": cta.codigo == "40",
                    "actividad_flujo": flujo,
                }

            b_add, b_upd, b_del = st.columns([1.0, 1.15, 0.9])
            if b_add.button("Agregar línea", key=f"btn_add_line_{indice}", width="stretch"):
                nueva = _construir_fila_manual()
                if nueva is not None:
                    filas.append(nueva)
                    item.filas_editables = filas
                    st.session_state[pending_sel_key] = len(filas) - 1
                    st.session_state[rev_key] = rev + 1
                    st.rerun()

            if b_upd.button(
                "Actualizar fila",
                key=f"btn_upd_line_{indice}",
                disabled=(not filas),
                width="stretch",
            ):
                prev_exp = str(filas[sel_idx].get("explicacion") or "").strip()
                prev_cod = str(filas[sel_idx].get("codigo") or "").strip()
                exp_uso = prev_exp if prev_cod == cuenta_txt.strip() else ""
                actualizada = _construir_fila_manual(exp_uso)
                if actualizada is not None:
                    filas[sel_idx] = actualizada
                    item.filas_editables = filas
                    st.session_state[rev_key] = rev + 1
                    st.rerun()

            if b_del.button(
                "Quitar fila",
                key=f"btn_del_line_{indice}",
                disabled=(not filas),
                width="stretch",
            ):
                filas.pop(sel_idx)
                item.filas_editables = filas
                st.session_state.pop(err_key, None)
                if filas:
                    st.session_state[pending_sel_key] = max(0, min(sel_idx, len(filas) - 1))
                st.session_state[rev_key] = rev + 1
                st.rerun()

            if err_key in st.session_state:
                st.error(st.session_state[err_key])

    validacion = validar_filas_editadas(
        filas,
        item.operacion.numero_original,
        glosa_actual,
    )

    if validacion.esta_cuadrado:
        badge_html = '<span class="pcge-badge-ok">✓ El asiento cuadra</span>'
    else:
        badge_html = (
            f'<span class="pcge-badge-err">✗ No cuadra · Diferencia: S/ {validacion.diferencia:,.2f}</span>'
        )

    st.markdown(
        '<div class="pcge-status-bar">'
        '<div class="pcge-totals">'
        f"<span>Debe: {validacion.total_debe:,.2f}</span>"
        f"<span>Haber: {validacion.total_haber:,.2f}</span>"
        "</div>"
        f"{badge_html}"
        "</div>",
        unsafe_allow_html=True,
    )

    if not validacion.esta_cuadrado:
        if validacion.total_debe != validacion.total_haber:
            st.error(
                f"El asiento no cuadra (Debe: S/ {validacion.total_debe:,.2f} vs "
                f"Haber: S/ {validacion.total_haber:,.2f} — diferencia: S/ {validacion.diferencia:,.2f}). "
                "Corrige las líneas hasta cuadrarlo antes de confirmar."
            )
        elif validacion.errores:
            st.error(" · ".join(validacion.errores))

    return filas, validacion
