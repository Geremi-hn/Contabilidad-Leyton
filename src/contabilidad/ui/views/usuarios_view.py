"""Vista de administración de usuarios (solo rol admin): alta, activación, rol, contraseña y auditoría."""

from __future__ import annotations

import streamlit as st

from contabilidad.db.autorizacion import Actor
from contabilidad.db.repositories import AuditoriaRepository, UsuarioRepository
from contabilidad.domain.exceptions import ContabilidadError
from contabilidad.domain.permisos import Permiso, Rol, rol_tiene_permiso
from contabilidad.ui.sesion_usuario import obtener_actor, obtener_db

_ROLES = [Rol.EMPLEADO.value, Rol.ADMIN.value]
_ETIQUETA_ROL = {"admin": "Administrador", "empleado": "Empleado"}


def _accion(descripcion: str, fn) -> None:
    """Ejecuta una acción de repositorio mostrando éxito o el error de negocio y recargando."""
    try:
        fn()
    except ContabilidadError as err:
        st.error(str(err))
    else:
        st.session_state["_msg_usuarios"] = descripcion
        st.rerun()


def _render_crear(repo: UsuarioRepository, actor: Actor) -> None:
    st.subheader("Crear usuario")
    st.caption(
        "La contraseña es temporal: el usuario deberá cambiarla en su primer ingreso. "
        "Entréguesela por un canal seguro."
    )
    with st.form("form_crear_usuario", clear_on_submit=True):
        c1, c2 = st.columns(2)
        usuario = c1.text_input("Usuario", key="usr_nuevo_usuario", help="3 a 40 caracteres, sin espacios.")
        nombre = c2.text_input("Nombre completo (opcional)", key="usr_nuevo_nombre")
        c3, c4 = st.columns(2)
        rol = c3.selectbox(
            "Rol", _ROLES, format_func=lambda r: _ETIQUETA_ROL[r], key="usr_nuevo_rol"
        )
        password = c4.text_input(
            "Contraseña temporal", type="password", key="usr_nuevo_pw", help="Mínimo 10 caracteres."
        )
        enviar = st.form_submit_button("Crear usuario", key="btn_usr_crear", type="primary")
    if enviar:
        _accion(
            f"Usuario «{usuario.strip()}» creado.",
            lambda: repo.crear(
                actor=actor, usuario=usuario, password=password, rol=rol, nombre=nombre
            ),
        )


def _render_lista(repo: UsuarioRepository, actor: Actor) -> None:
    st.subheader("Usuarios")
    usuarios = repo.listar(actor=actor)
    admins_activos = repo.contar_admins_activos()
    st.dataframe(
        [
            {
                "Usuario": u.usuario,
                "Nombre": u.nombre,
                "Rol": _ETIQUETA_ROL.get(u.rol, u.rol),
                "Estado": "Activo" if u.activo else "Desactivado",
                "Cambio de contraseña pendiente": "Sí" if u.debe_cambiar_password else "No",
                "Creado": u.created_at,
            }
            for u in usuarios
        ],
        width="stretch",
        hide_index=True,
    )

    for u in usuarios:
        es_yo = u.id == actor.usuario_id
        ultimo_admin = u.rol == Rol.ADMIN.value and u.activo and admins_activos <= 1
        titulo = f"{u.usuario} · {_ETIQUETA_ROL.get(u.rol, u.rol)} · {'activo' if u.activo else 'desactivado'}"
        with st.expander(titulo, expanded=False):
            c1, c2 = st.columns(2)
            with c1:
                if ultimo_admin:
                    st.caption("Es el único administrador activo: no se puede desactivar ni cambiar su rol.")
                elif es_yo and u.activo:
                    st.caption("No puede desactivar su propia cuenta.")
                elif u.activo:
                    if st.button("Desactivar usuario", key=f"btn_usr_desactivar_{u.id}"):
                        _accion(
                            f"Usuario «{u.usuario}» desactivado.",
                            lambda: repo.desactivar(actor=actor, usuario_id=u.id),
                        )
                else:
                    if st.button("Activar usuario", key=f"btn_usr_activar_{u.id}"):
                        _accion(
                            f"Usuario «{u.usuario}» activado.",
                            lambda: repo.activar(actor=actor, usuario_id=u.id),
                        )
            with c2:
                if ultimo_admin or es_yo:
                    st.caption("No puede cambiar su propio rol.")
                else:
                    nuevo_rol = st.selectbox(
                        "Rol",
                        _ROLES,
                        index=_ROLES.index(u.rol),
                        format_func=lambda r: _ETIQUETA_ROL[r],
                        key=f"sel_usr_rol_{u.id}",
                    )
                    if nuevo_rol != u.rol and st.button("Aplicar rol", key=f"btn_usr_rol_{u.id}"):
                        _accion(
                            f"Rol de «{u.usuario}» cambiado a {_ETIQUETA_ROL[nuevo_rol]}.",
                            lambda: repo.cambiar_rol(actor=actor, usuario_id=u.id, rol=nuevo_rol),
                        )
            if not es_yo:
                st.markdown("**Restablecer contraseña**")
                with st.form(f"form_usr_reset_{u.id}", clear_on_submit=True):
                    pw = st.text_input(
                        "Contraseña temporal nueva",
                        type="password",
                        key=f"pw_usr_reset_{u.id}",
                        help="Mínimo 10 caracteres. El usuario deberá cambiarla al ingresar.",
                    )
                    enviar_reset = st.form_submit_button(
                        "Restablecer contraseña", key=f"btn_usr_reset_{u.id}"
                    )
                if enviar_reset:
                    _accion(
                        f"Contraseña de «{u.usuario}» restablecida (deberá cambiarla al ingresar).",
                        lambda: repo.restablecer_password(
                            actor=actor, usuario_id=u.id, password_temporal=pw
                        ),
                    )


def _render_auditoria(actor: Actor) -> None:
    st.subheader("Registro de auditoría")
    st.caption("Solo lectura. Muestra los últimos 1000 eventos (accesos, denegaciones y cambios).")
    filas = AuditoriaRepository(obtener_db()).listar(actor=actor, limite=1000)
    acciones = sorted({a.accion for a in filas})
    elegida = st.selectbox(
        "Filtrar por acción",
        ["(todas)"] + acciones,
        key="sel_aud_accion",
        help="Por ejemplo: login_fallido (bloqueos), cli.reset_password (restablecimientos desde consola).",
    )
    if elegida != "(todas)":
        filas = [a for a in filas if a.accion == elegida]
    st.dataframe(
        [
            {
                "Fecha": a.fecha,
                "Usuario": a.usuario,
                "Acción": a.accion,
                "Objeto": a.objeto,
                "Resultado": a.resultado,
                "Detalle": a.detalle,
            }
            for a in filas
        ],
        width="stretch",
        hide_index=True,
    )


def render_vista_usuarios() -> None:
    """Administración de usuarios. Re-valida el permiso aunque la navegación ya lo oculte."""
    actor = obtener_actor()
    if actor is None or not rol_tiene_permiso(actor.rol, Permiso.USUARIOS_ADMINISTRAR):
        st.error("Acceso denegado: esta sección es solo para administradores.")
        return

    st.header("Usuarios")
    msg = st.session_state.pop("_msg_usuarios", None)
    if msg:
        st.success(msg)

    repo = UsuarioRepository(obtener_db())
    try:
        tab_lista, tab_crear, tab_aud = st.tabs(["Usuarios", "Crear usuario", "Auditoría"])
        with tab_lista:
            _render_lista(repo, actor)
        with tab_crear:
            _render_crear(repo, actor)
        with tab_aud:
            _render_auditoria(actor)
    except ContabilidadError as err:  # p. ej. PermisoDenegado si el rol cambió durante la sesión
        st.error(str(err))

