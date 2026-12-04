"""Pantallas de acceso: inicio de sesión, creación del primer administrador y cambio de contraseña forzado."""

from __future__ import annotations

import html

import streamlit as st

from contabilidad.db.autorizacion import Actor, crear_admin_inicial, iniciar_sesion
from contabilidad.db.repositories import UsuarioRepository
from contabilidad.domain.exceptions import AutenticacionError, ContabilidadError
from contabilidad.ui.sesion_usuario import CLAVE_TOKEN, limpiar_estado_usuario, obtener_db

_CSS_LOGIN = """
<style>
section[data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"],
[data-testid="stExpandSidebarButton"] { display: none !important; }
.pcge-login-brand { text-align: center; margin: 2.5rem 0 1.2rem 0; }
.pcge-login-title { font-size: 1.9rem; font-weight: 800; color: #1b4965; letter-spacing: -0.02em; line-height: 1.15; }
.pcge-login-sub { font-size: 0.92rem; color: #4a6075; margin-top: 0.35rem; }
.pcge-login-head { font-size: 1.15rem; font-weight: 700; color: #162130; margin: 0 0 0.2rem 0; }
.pcge-login-help { font-size: 0.85rem; color: #4a6075; margin-bottom: 0.6rem; }
</style>
"""


def _marco(titulo: str, ayuda: str):
    """Cabecera de marca y tarjeta centrada; devuelve el contenedor donde dibujar el formulario."""
    st.markdown(_CSS_LOGIN, unsafe_allow_html=True)
    _, centro, _ = st.columns([1, 1.25, 1])
    with centro:
        st.markdown(
            '<div class="pcge-login-brand"><div class="pcge-login-title">Contabilidad PCGE</div>'
            '<div class="pcge-login-sub">Aplicación de escritorio · 100% local</div></div>',
            unsafe_allow_html=True,
        )
        tarjeta = st.container(border=True)
        with tarjeta:
            st.markdown(
                f'<div class="pcge-login-head">{titulo}</div><div class="pcge-login-help">{ayuda}</div>',
                unsafe_allow_html=True,
            )
    return tarjeta


def _iniciar(actor: Actor) -> None:
    limpiar_estado_usuario()  # nada del usuario anterior en esta pestaña
    st.session_state[CLAVE_TOKEN] = actor.token
    st.rerun()


def render_vista_login() -> None:
    """Formulario de inicio de sesión (mensajes de error genéricos)."""
    tarjeta = _marco("Iniciar sesión", "Ingrese con su usuario y contraseña.")
    with tarjeta:
        with st.form("form_login", clear_on_submit=True):
            usuario = st.text_input("Usuario", key="login_usuario")
            password = st.text_input("Contraseña", type="password", key="login_password")
            enviar = st.form_submit_button(
                "Iniciar sesión", key="btn_login", type="primary", width="stretch"
            )
        if enviar:
            if not usuario.strip() or not password:
                st.error("Ingrese su usuario y contraseña.")
            else:
                try:
                    actor = iniciar_sesion(obtener_db(), usuario, password)
                except AutenticacionError as err:  # incluye CuentaBloqueada
                    st.error(str(err))
                else:
                    _iniciar(actor)
        st.caption("¿Olvidó su contraseña? Pida a un administrador que la restablezca.")


def render_vista_admin_inicial() -> None:
    """Se muestra SOLO mientras la tabla de usuarios está vacía."""
    tarjeta = _marco(
        "Crear administrador inicial",
        "Aún no hay usuarios. Cree la cuenta de administrador para empezar a usar la aplicación.",
    )
    with tarjeta:
        with st.form("form_admin_inicial", clear_on_submit=True):
            usuario = st.text_input("Usuario", key="admin_usuario", help="3 a 40 caracteres, sin espacios.")
            password = st.text_input(
                "Contraseña", type="password", key="admin_password", help="Mínimo 10 caracteres."
            )
            confirma = st.text_input("Repetir contraseña", type="password", key="admin_password2")
            enviar = st.form_submit_button(
                "Crear administrador", key="btn_crear_admin", type="primary", width="stretch"
            )
        if enviar:
            if password != confirma:
                st.error("Las contraseñas no coinciden.")
            else:
                try:
                    actor = crear_admin_inicial(obtener_db(), usuario, password)
                except AutenticacionError as err:
                    st.error(str(err))
                else:
                    _iniciar(actor)


def render_vista_cambio_forzado(actor: Actor) -> None:
    """Obliga a elegir una contraseña propia tras un alta o un restablecimiento por el administrador."""
    from contabilidad.db.autorizacion import cerrar_sesion

    tarjeta = _marco(
        "Cambie su contraseña",
        f"Hola, <b>{html.escape(actor.usuario)}</b>. Debe elegir una contraseña nueva antes de continuar.",
    )
    with tarjeta:
        with st.form("form_cambio_forzado", clear_on_submit=True):
            actual = st.text_input("Contraseña actual (temporal)", type="password", key="cf_actual")
            nueva = st.text_input("Nueva contraseña", type="password", key="cf_nueva", help="Mínimo 10 caracteres.")
            confirma = st.text_input("Repetir nueva contraseña", type="password", key="cf_confirma")
            enviar = st.form_submit_button(
                "Guardar y continuar", key="btn_cf_guardar", type="primary", width="stretch"
            )
        if enviar:
            if nueva != confirma:
                st.error("La confirmación no coincide con la nueva contraseña.")
            else:
                try:
                    UsuarioRepository(obtener_db()).cambiar_propia_password(
                        actor=actor, actual=actual, nueva=nueva
                    )
                except ContabilidadError as err:
                    st.error(str(err))
                else:
                    st.rerun()
        if st.button("Cerrar sesión", key="btn_cf_salir"):
            cerrar_sesion(actor.token, obtener_db())
            limpiar_estado_usuario()
            st.rerun()
