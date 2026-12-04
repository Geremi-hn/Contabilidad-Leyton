"""Sesión de usuario en la UI: actor validado en cada rerun, permisos para ocultar widgets y bloque de usuario."""

from __future__ import annotations

import html

import streamlit as st

from contabilidad.db.autorizacion import (
    Actor,
    actor_desde_token,
    cerrar_sesion,
    debe_cambiar_password,
)
from contabilidad.db.database import DatabaseManager
from contabilidad.db.repositories import UsuarioRepository
from contabilidad.domain.exceptions import ContabilidadError
from contabilidad.domain.permisos import Permiso, rol_tiene_permiso

CLAVE_TOKEN = "auth_token"

_ETIQUETA_ROL = {"admin": "Administrador", "empleado": "Empleado"}


def limpiar_estado_usuario() -> None:
    """Borra TODO el ``st.session_state`` de la pestaña (caso en curso, historial_id, reportes en caché,
    editores, entradas, moneda, navegación, token...) para que un usuario no herede datos de otro.

    No conserva nada específico de usuario; la app recrea sus valores por defecto en el siguiente rerun.
    """
    for k in list(st.session_state.keys()):
        try:
            del st.session_state[k]
        except KeyError:
            pass


def obtener_db() -> DatabaseManager:
    return DatabaseManager()


def obtener_actor() -> Actor | None:
    """Actor vigente para ``st.session_state['auth_token']`` (se valida contra la BD en cada llamada)."""
    token = st.session_state.get(CLAVE_TOKEN)
    if not token:
        return None
    actor = actor_desde_token(obtener_db(), token)
    if actor is None:
        # Token caducado, cerrado o de un usuario desactivado: se olvida junto con sus datos de sesión.
        limpiar_estado_usuario()
    return actor


def requiere_permiso(permiso: Permiso | str) -> bool:
    """True si el usuario actual (rol releído de la BD) tiene el permiso. Solo para mostrar/ocultar UI."""
    actor = obtener_actor()
    return actor is not None and rol_tiene_permiso(actor.rol, permiso)


def requiere_cambio_password(actor: Actor) -> bool:
    return debe_cambiar_password(obtener_db(), actor)


def _cerrar_sesion_cb() -> None:
    cerrar_sesion(st.session_state.get(CLAVE_TOKEN), obtener_db())
    limpiar_estado_usuario()


def render_bloque_usuario() -> None:
    """Bloque de la barra lateral: nombre, rol, cambio de contraseña y cierre de sesión."""
    actor = obtener_actor()
    if actor is None:
        return
    st.markdown('<div class="pcge-side-section">Usuario</div>', unsafe_allow_html=True)
    etiqueta = _ETIQUETA_ROL.get(actor.rol, actor.rol)
    st.markdown(
        '<div style="display:flex;align-items:center;gap:0.5rem;flex-wrap:wrap;">'
        f'<span style="font-weight:700;color:#ffffff;">{html.escape(actor.usuario)}</span>'
        f'<span style="background:#8fc4f0;color:#0d253d;border-radius:999px;padding:0.05rem 0.6rem;'
        f'font-size:0.72rem;font-weight:700;">{html.escape(etiqueta)}</span></div>',
        unsafe_allow_html=True,
    )
    with st.expander("Cambiar mi contraseña", icon=":material/key:"):
        with st.form("form_cambiar_pw", clear_on_submit=True):
            actual = st.text_input("Contraseña actual", type="password", key="pw_actual")
            nueva = st.text_input("Nueva contraseña", type="password", key="pw_nueva")
            confirma = st.text_input("Repetir nueva contraseña", type="password", key="pw_confirma")
            enviar = st.form_submit_button("Guardar contraseña", key="btn_cambiar_pw")
        if enviar:
            if nueva != confirma:
                st.error("La confirmación no coincide con la nueva contraseña.")
            else:
                try:
                    UsuarioRepository(obtener_db()).cambiar_propia_password(
                        actor=actor, actual=actual, nueva=nueva
                    )
                    st.success("Contraseña actualizada.")
                except ContabilidadError as err:
                    st.error(str(err))
    st.button(
        "Cerrar sesión",
        key="btn_cerrar_sesion",
        icon=":material/logout:",
        width="stretch",
        on_click=_cerrar_sesion_cb,
    )
