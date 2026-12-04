"""Punto de entrada principal de la aplicación de escritorio Contabilidad PCGE."""

from __future__ import annotations

import sys
from pathlib import Path

_SRC_DIR = Path(__file__).resolve().parent / "src"
if _SRC_DIR.is_dir() and str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

import streamlit as st

from contabilidad.db.autorizacion import Actor, hay_usuarios
from contabilidad.domain.permisos import Permiso, rol_tiene_permiso
from contabilidad.ui.background import iniciar_precarga_motor_ml
from contabilidad.ui.sesion_usuario import (
    obtener_actor,
    obtener_db,
    render_bloque_usuario,
    requiere_cambio_password,
    requiere_permiso,
)
from contabilidad.ui.state import SesionCaso
from contabilidad.ui.theme import inyectar_estilos_pcge
from contabilidad.ui.tipo_cambio_ui import render_bloque_tipo_cambio_sidebar
from contabilidad.ui.views.aprendizaje_view import render_vista_aprendizaje
from contabilidad.ui.views.confirmacion import render_vista_confirmacion
from contabilidad.ui.views.estados_view import render_vista_estados
from contabilidad.ui.views.historial_view import render_vista_historial
from contabilidad.ui.views.ingreso_caso import render_vista_ingreso
from contabilidad.ui.views.login_view import (
    render_vista_admin_inicial,
    render_vista_cambio_forzado,
    render_vista_login,
)
from contabilidad.ui.views.ratios_view import render_vista_ratios
from contabilidad.ui.views.tipo_cambio_view import render_vista_tipo_cambio
from contabilidad.ui.views.usuarios_view import render_vista_usuarios

# Páginas que requieren un permiso concreto (se re-comprueba al despachar, no solo al construir el menú).
PAGINAS_RESTRINGIDAS: dict[str, Permiso] = {
    "usuarios": Permiso.USUARIOS_ADMINISTRAR,
    "tipo_cambio": Permiso.TC_CONSULTAR,
}

def paginas_visibles(rol: str | None = None) -> dict[str, str]:
    """Devuelve el menú ordenado {clave: etiqueta} (iconos Material integrados de Streamlit).

    'usuarios' solo existe para roles con usuarios.administrar y 'tipo_cambio' para roles con tc.consultar.
    """
    paginas = {
        "ingreso": ":material/account_balance: 1 · Balance inicial",
        "confirmacion": ":material/receipt_long: 2 · Operaciones y asientos",
        "estados": ":material/assessment: 3 · Estados, flujo y ratios",
        "historial": ":material/history: 4 · Historial",
        "aprendizaje": ":material/psychology: 5 · Aprendizaje",
    }
    if rol_tiene_permiso(rol, Permiso.TC_CONSULTAR):
        paginas["tipo_cambio"] = ":material/currency_exchange: Tipo de cambio"
    if rol_tiene_permiso(rol, Permiso.USUARIOS_ADMINISTRAR):
        paginas["usuarios"] = ":material/group: Usuarios"
    return paginas


def _puerta_de_acceso() -> Actor:
    """Puerta de login: sin usuarios -> admin inicial; sin sesión válida -> login. Detiene el script si no pasa."""
    if not hay_usuarios(obtener_db()):
        render_vista_admin_inicial()
        st.stop()
    actor = obtener_actor()
    if actor is None:
        render_vista_login()
        st.stop()
    if requiere_cambio_password(actor):
        render_vista_cambio_forzado(actor)
        st.stop()
    return actor


def main() -> None:
    st.set_page_config(
        page_title="Contabilidad Financiera PCGE",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    inyectar_estilos_pcge()
    iniciar_precarga_motor_ml()

    actor = _puerta_de_acceso()
    paginas = paginas_visibles(actor.rol)

    if "pagina_activa" not in st.session_state:
        st.session_state["pagina_activa"] = "ingreso"
    solicitada: str | None = None
    if "navegar_a" in st.session_state:
        destino = st.session_state.pop("navegar_a")
        if destino == "ratios":
            destino = "estados"
        solicitada = destino
    elif "nav_radio" not in st.session_state:
        st.session_state["nav_radio"] = "ingreso"
    elif st.session_state["nav_radio"] not in paginas:
        solicitada = st.session_state["nav_radio"]
    acceso_denegado = False
    if solicitada is not None:
        if solicitada in paginas:
            st.session_state["nav_radio"] = solicitada
            st.session_state["pagina_activa"] = solicitada
        else:
            # Navegación forzada a una página no permitida (p. ej. 'usuarios' siendo empleado).
            acceso_denegado = solicitada in PAGINAS_RESTRINGIDAS
            st.session_state["nav_radio"] = "ingreso"
            st.session_state["pagina_activa"] = "ingreso"
    with st.sidebar:
        st.markdown(
            '<div class="pcge-side-brand">'
            '<div class="pcge-side-title">Contabilidad PCGE</div>'
            '<div class="pcge-side-sub">Aplicación de escritorio · 100% local</div>'
            "</div>"
            '<div class="pcge-side-section">Navegación</div>',
            unsafe_allow_html=True,
        )
        pagina = st.radio(
            "Navegación",
            options=list(paginas.keys()),
            format_func=lambda p: paginas[p],
            key="nav_radio",
            label_visibility="collapsed",
        )
        st.session_state["pagina_activa"] = pagina

        render_bloque_tipo_cambio_sidebar()

        sesion: SesionCaso | None = st.session_state.get("sesion_caso")
        if sesion is not None:
            st.markdown('<div class="pcge-side-section">Acciones</div>', unsafe_allow_html=True)
            nuevo_ejercicio = st.button(
                "Nuevo ejercicio", key="btn_nuevo_ejercicio", icon=":material/add_circle:", width="stretch"
            )
            st.markdown('<div class="pcge-side-section">Caso en curso</div>', unsafe_allow_html=True)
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

            if nuevo_ejercicio:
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

        render_bloque_usuario()

    if acceso_denegado:
        st.error("Acceso denegado: no tiene permiso para abrir esa sección.")
        return
    pagina_destino = st.session_state["pagina_activa"]
    permiso_req = PAGINAS_RESTRINGIDAS.get(pagina_destino)
    if permiso_req is not None and not requiere_permiso(permiso_req):
        st.error("Acceso denegado: no tiene permiso para abrir esa sección.")
        return

    if st.session_state["pagina_activa"] == "ingreso":
        render_vista_ingreso()
    elif st.session_state["pagina_activa"] == "confirmacion":
        render_vista_confirmacion()
    elif st.session_state["pagina_activa"] == "historial":
        render_vista_historial()
    elif st.session_state["pagina_activa"] == "aprendizaje":
        render_vista_aprendizaje()
    elif st.session_state["pagina_activa"] == "usuarios":
        render_vista_usuarios()
    elif st.session_state["pagina_activa"] == "tipo_cambio":
        render_vista_tipo_cambio()
    elif st.session_state["pagina_activa"] == "ratios":
        render_vista_ratios()
    else:
        render_vista_estados()


if __name__ == "__main__":
    main()
