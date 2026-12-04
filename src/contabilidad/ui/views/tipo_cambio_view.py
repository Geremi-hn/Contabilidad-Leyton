"""Vista de Tipo de cambio: tasas vigentes e historial (todos) y registro de nueva tasa (solo admin)."""

from __future__ import annotations

from decimal import Decimal

import streamlit as st

from contabilidad.config import MONEDA_BASE, MONEDAS_EXTRANJERAS
from contabilidad.domain.exceptions import ContabilidadError
from contabilidad.domain.moneda import TipoCambio, formatear_tasa, parsear_tasa_texto
from contabilidad.domain.permisos import Permiso
from contabilidad.ui.sesion_usuario import obtener_actor, requiere_permiso
from contabilidad.ui.tipo_cambio_ui import obtener_repo_tc
from contabilidad.ui.theme import render_kpi_cards

_FILTRO_TODAS = "Todas"


def _parsear_tasa(texto: str) -> Decimal:
    """Texto -> Decimal validado (coma o punto decimal). Nunca pasa por float."""
    limpio = (texto or "").strip().replace(",", ".")
    if not limpio:
        raise ValueError("Ingrese la tasa (soles por 1 unidad de la moneda).")
    return parsear_tasa_texto(limpio)


def _registrar_cb() -> None:
    """Callback del botón: registra la tasa, deja el mensaje y limpia el formulario."""
    actor = obtener_actor()
    moneda = st.session_state.get("tc_moneda")
    try:
        tasa = _parsear_tasa(st.session_state.get("tc_tasa", ""))
        tc = obtener_repo_tc().registrar(
            actor=actor, moneda=moneda, tasa=tasa, nota=st.session_state.get("tc_nota", "")
        )
    except (ContabilidadError, ValueError) as err:
        st.session_state["_err_tc"] = str(err)
        st.session_state.pop("_msg_tc", None)
        return
    st.session_state.pop("_err_tc", None)
    st.session_state["_msg_tc"] = f"Tipo de cambio registrado: 1 {tc.moneda} = S/ {formatear_tasa(tc.tasa)}."
    st.session_state["tc_tasa"] = ""
    st.session_state["tc_nota"] = ""


def _render_formulario() -> None:
    st.subheader("Registrar nuevo tipo de cambio")
    st.caption(
        f"Soles ({MONEDA_BASE}) por 1 unidad de la moneda extranjera. "
        "Cada registro se conserva en el historial y pasa a ser la tasa vigente de esa moneda."
    )
    c1, c2, c3 = st.columns([1, 1.2, 2])
    moneda = c1.selectbox("Moneda", list(MONEDAS_EXTRANJERAS), key="tc_moneda")
    texto = c2.text_input("Tasa (S/ por unidad)", key="tc_tasa", placeholder="Ej.: 3.75")
    c3.text_input("Nota (opcional)", key="tc_nota", max_chars=200)

    valida = False
    if texto.strip():
        try:
            valor = _parsear_tasa(texto)
        except ValueError as err:
            st.warning(str(err))
        else:
            valida = True
            st.info(f"Se registrará: **1 {moneda} = S/ {formatear_tasa(valor)}**")
    st.button(
        "Registrar tipo de cambio",
        key="btn_tc_registrar",
        type="primary",
        icon=":material/currency_exchange:",
        disabled=not valida,
        on_click=_registrar_cb,
    )
    if st.session_state.get("_err_tc"):
        st.error(st.session_state["_err_tc"])
    if st.session_state.get("_msg_tc"):
        st.success(st.session_state["_msg_tc"])


def _fila(tc: TipoCambio, vigente: bool) -> dict:
    return {
        "Moneda": tc.moneda,
        "Tasa (S/ por unidad)": formatear_tasa(tc.tasa),
        "Fecha de registro": tc.fecha_registro,
        "Registrado por": tc.registrado_por,
        "Nota": tc.nota or "—",
        "Estado": "Vigente" if vigente else "Anterior",
    }


def render_vista_tipo_cambio() -> None:
    """Página 'Tipo de cambio'. El formulario solo se dibuja con tc.modificar; sin él, solo lectura."""
    actor = obtener_actor()
    st.markdown(
        '<div class="pcge-hero"><div>'
        '<div class="pcge-hero-title">Tipo de cambio</div>'
        '<div class="pcge-hero-sub">Tasas vigentes e historial. La contabilidad se lleva en soles; '
        "el tipo de cambio solo sirve para mostrar equivalentes.</div>"
        '</div><div class="pcge-hero-pill">Moneda base · PEN</div></div>',
        unsafe_allow_html=True,
    )
    if actor is None:
        st.error("Debe iniciar sesión para consultar el tipo de cambio.")
        return

    repo = obtener_repo_tc()
    vigentes = repo.vigentes(actor=actor)

    st.subheader("Tasas vigentes")
    if vigentes:
        render_kpi_cards(
            [
                (
                    f"1 {m}",
                    f"S/ {formatear_tasa(tc.tasa)}",
                    f"Registrado {tc.fecha_registro} · {tc.registrado_por}",
                    "base",
                )
                for m, tc in vigentes.items()
            ]
        )
        st.dataframe(
            [_fila(tc, True) for tc in vigentes.values()], width="stretch", hide_index=True
        )
    else:
        st.info("Todavía no hay tipos de cambio registrados.")

    if requiere_permiso(Permiso.TC_MODIFICAR):
        st.divider()
        _render_formulario()
    else:
        st.caption("Solo el administrador puede registrar o cambiar tipos de cambio.")

    st.divider()
    st.subheader("Historial")
    filtro = st.selectbox(
        "Filtrar por moneda", [_FILTRO_TODAS, *MONEDAS_EXTRANJERAS], key="tc_filtro_moneda"
    )
    historial = repo.historial(None if filtro == _FILTRO_TODAS else filtro, actor=actor)
    if historial:
        ids_vigentes = {tc.id for tc in vigentes.values()}
        st.dataframe(
            [_fila(tc, tc.id in ids_vigentes) for tc in historial], width="stretch", hide_index=True
        )
    else:
        st.caption("Sin registros para el filtro elegido.")
