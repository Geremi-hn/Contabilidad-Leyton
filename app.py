"""Punto de entrada principal de la aplicación de escritorio Contabilidad PCGE."""

from __future__ import annotations

import sys
from pathlib import Path

_SRC_DIR = Path(__file__).resolve().parent / "src"
if _SRC_DIR.is_dir() and str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

import streamlit as st

from contabilidad.ui.background import iniciar_precarga_motor_ml
from contabilidad.ui.state import SesionCaso
from contabilidad.ui.theme import inyectar_estilos_pcge
from contabilidad.ui.views.aprendizaje_view import render_vista_aprendizaje
from contabilidad.ui.views.confirmacion import render_vista_confirmacion
from contabilidad.ui.views.estados_view import render_vista_estados
from contabilidad.ui.views.historial_view import render_vista_historial
from contabilidad.ui.views.ingreso_caso import render_vista_ingreso
from contabilidad.ui.views.ratios_view import render_vista_ratios

_TITULOS_PAGINA = {
    "ingreso": "1. Balance Inicial",
    "confirmacion": "2. Operaciones y Asientos",
    "estados": "3. Estados, Flujo y Ratios",
    "historial": "4. Historial de Ejercicios",
    "aprendizaje": "5. Aprendizaje Automático",
}


def main() -> None:
    st.set_page_config(
        page_title="Contabilidad Financiera PCGE",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    inyectar_estilos_pcge()
    iniciar_precarga_motor_ml()

    if "pagina_activa" not in st.session_state:
        st.session_state["pagina_activa"] = "ingreso"
    if "navegar_a" in st.session_state:
        destino = st.session_state.pop("navegar_a")
        if destino == "ratios":
            destino = "estados"
        st.session_state["nav_radio"] = destino
        st.session_state["pagina_activa"] = destino
    elif "nav_radio" not in st.session_state or st.session_state["nav_radio"] not in _TITULOS_PAGINA:
        st.session_state["nav_radio"] = "ingreso"

    with st.sidebar:
        st.markdown(
            '<div class="pcge-side-brand">'
            '<div class="pcge-side-title">Contabilidad PCGE</div>'
            '<div class="pcge-side-sub">Aplicación de escritorio · 100% local</div>'
            "</div>",
            unsafe_allow_html=True,
        )
        pagina = st.radio(
            "Navegación",
            options=list(_TITULOS_PAGINA.keys()),
            format_func=lambda p: _TITULOS_PAGINA[p],
            key="nav_radio",
        )
        st.session_state["pagina_activa"] = pagina

        sesion: SesionCaso | None = st.session_state.get("sesion_caso")
        if sesion is not None:
            st.divider()
            st.markdown(f"**{sesion.titulo}**")
            if sesion.empresa:
                st.caption(sesion.empresa)
            st.markdown(
                f"- Balance Inicial: {'Listo' if sesion.balance_inicial_finalizado or sesion.saldos_iniciales else 'Pendiente'}\n"
                f"- Confirmadas: **{sesion.total_confirmadas}/{sesion.total_m}**\n"
                f"- Reportes: {'Generados' if sesion.estados_generados else 'Por generar'}"
            )
            if sesion.total_m > 0:
                st.progress(sesion.total_confirmadas / sesion.total_m)

            if st.button("Nuevo ejercicio", key="btn_nuevo_ejercicio", width="stretch"):
                for k in (
                    "sesion_caso",
                    "saldos_editor_data",
                    "input_enunciado",
                    "input_excluidas",
                    "txt_op_directa",
                    "txt_nueva_op_1a1",
                    "_cache_reportes_pcge",
                ):
                    st.session_state.pop(k, None)
                st.session_state["navegar_a"] = "ingreso"
                st.rerun()

    if st.session_state["pagina_activa"] == "ingreso":
        render_vista_ingreso()
    elif st.session_state["pagina_activa"] == "confirmacion":
        render_vista_confirmacion()
    elif st.session_state["pagina_activa"] == "historial":
        render_vista_historial()
    elif st.session_state["pagina_activa"] == "aprendizaje":
        render_vista_aprendizaje()
    elif st.session_state["pagina_activa"] == "ratios":
        render_vista_ratios()
    else:
        render_vista_estados()


if __name__ == "__main__":
    main()
