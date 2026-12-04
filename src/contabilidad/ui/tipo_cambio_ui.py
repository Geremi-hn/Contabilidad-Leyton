"""Elementos de UI compartidos del tipo de cambio: tasas vigentes, selector de equivalente y barra lateral."""

from __future__ import annotations

import html
from decimal import Decimal

import streamlit as st

from contabilidad.db.repositories import TipoCambioRepository
from contabilidad.domain.exceptions import PermisoDenegado
from contabilidad.domain.moneda import (
    MONEDA_BASE,
    TipoCambio,
    convertir_desde_pen,
    formatear_tasa,
    texto_tipo_cambio,
)
from contabilidad.ui.sesion_usuario import obtener_actor, obtener_db

CLAVE_MONEDA_EQUIVALENTE = "moneda_equivalente"  # valor persistente entre páginas
CLAVE_SELECTOR = "sel_moneda_equivalente"  # widget (Streamlit lo olvida al dejar de dibujarlo)
OPCION_SOLO_PEN = f"Solo {MONEDA_BASE}"


def obtener_repo_tc() -> TipoCambioRepository:
    return TipoCambioRepository(obtener_db())


def tasas_vigentes() -> dict[str, TipoCambio]:
    """Tasas vigentes (rol releído de la BD); vacío si no hay sesión o no tiene tc.consultar."""
    actor = obtener_actor()
    if actor is None:
        return {}
    try:
        return obtener_repo_tc().vigentes(actor=actor)
    except PermisoDenegado:
        return {}


def _copiar_seleccion() -> None:
    st.session_state[CLAVE_MONEDA_EQUIVALENTE] = st.session_state.get(CLAVE_SELECTOR, OPCION_SOLO_PEN)


def render_selector_equivalente() -> TipoCambio | None:
    """Selector 'Mostrar equivalente en'. Devuelve la tasa vigente elegida o None ('Solo PEN').

    Solo ofrece monedas con tasa registrada. La elección vive en ``st.session_state['moneda_equivalente']``.
    """
    vigentes = tasas_vigentes()
    opciones = [OPCION_SOLO_PEN, *vigentes.keys()]
    guardada = st.session_state.get(CLAVE_MONEDA_EQUIVALENTE, OPCION_SOLO_PEN)
    if guardada not in opciones:
        guardada = OPCION_SOLO_PEN
        st.session_state[CLAVE_MONEDA_EQUIVALENTE] = guardada
    if st.session_state.get(CLAVE_SELECTOR) not in opciones:
        st.session_state.pop(CLAVE_SELECTOR, None)
    elegida = st.selectbox(
        "Mostrar equivalente en",
        options=opciones,
        index=opciones.index(guardada),
        key=CLAVE_SELECTOR,
        on_change=_copiar_seleccion,
        help="Equivalente informativo con el tipo de cambio vigente; la contabilidad sigue en soles.",
    )
    st.session_state[CLAVE_MONEDA_EQUIVALENTE] = elegida
    return vigentes.get(elegida)


def render_aviso_equivalente(
    tc: TipoCambio, montos: list[tuple[str, Decimal]] | None = None
) -> None:
    """Leyenda visible de la tasa usada y, opcionalmente, equivalentes de importes monetarios clave."""
    st.caption(f"Tipo de cambio: {texto_tipo_cambio(tc)}")
    if montos:
        partes = [
            f"{nombre}: {tc.moneda} {convertir_desde_pen(m, tc.tasa):,.2f}" for nombre, m in montos
        ]
        st.caption("Equivalentes — " + " · ".join(partes))


def render_bloque_tipo_cambio_sidebar() -> None:
    """Bloque compacto 'Tipo de cambio vigente' (nada si no hay tasas registradas)."""
    vigentes = tasas_vigentes()
    if not vigentes:
        return
    filas = []
    for moneda, tc in vigentes.items():
        d = tc.fecha_registro[:10]  # AAAA-MM-DD
        corto = f"{d[8:10]}/{d[5:7]}" if len(d) == 10 else d
        filas.append(
            f'<div class="pcge-side-tc-row"><b>{html.escape(moneda)}</b>'
            f"<span>{formatear_tasa(tc.tasa)} · {html.escape(corto)}</span></div>"
        )
    st.markdown(
        '<div class="pcge-side-section">Tipo de cambio vigente</div>'
        f'<div class="pcge-side-tc">{"".join(filas)}</div>',
        unsafe_allow_html=True,
    )
