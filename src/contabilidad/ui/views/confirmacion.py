"""Vista 2: Ingreso de operaciones 1 por 1, confirmación editable y Cuentas T en vivo."""

from __future__ import annotations

import html

import streamlit as st

from contabilidad.domain.exceptions import ContabilidadError
from contabilidad.ui.background import aprender_en_segundo_plano, obtener_motor_ml
from contabilidad.ui.sesion_usuario import obtener_actor
from contabilidad.ui.components.asiento_editor import render_asiento_editor
from contabilidad.ui.components.cuentas_t_view import render_cuentas_t
from contabilidad.ui.explicacion import (
    construir_explicacion_montos,
    obtener_subtitulo_fuente,
)
from contabilidad.ui.state import (
    EstadoOperacionUI,
    SesionCaso,
    validar_filas_editadas,
)
from contabilidad.ui.theme import render_stepper

UMBRAL_CONFIANZA_BAJA = 0.55

_ICONOS_ESTADO = {
    EstadoOperacionUI.PENDIENTE: "⏳",
    EstadoOperacionUI.EDITANDO: "📝",
    EstadoOperacionUI.CONFIRMADA: "✅",
    EstadoOperacionUI.RECHAZADA: "❌",
    EstadoOperacionUI.EXCLUIDA: "🚫",
}


def _render_entrada_directa_vacia() -> None:
    """Permite escribir la Operación N° 1 si el usuario entra directo sin Balance Inicial."""
    render_stepper(
        paso_activo=2,
        balance_ok=False,
        ops_confirmadas=0,
        estados_listos=False,
        titulo_sub="Operaciones 1 por 1",
    )

    st.markdown(
        '<div class="pcge-op-header">'
        '<div class="pcge-op-title">Paso 2 · Ingresa la Operación N° 1</div>'
        '<div class="pcge-op-source">'
        "Escribe la operación para clasificar las cuentas automáticamente, revisar el asiento "
        "y modificarlo manualmente si hace falta."
        "</div></div>",
        unsafe_allow_html=True,
    )

    with st.container(border=True):
        texto_op = st.text_area(
            "Descripción de la operación",
            height=105,
            key="txt_op_directa",
            placeholder="Ej.: Se compran S/. 10 000 (añadir el IGV) de mercaderías. 50% al contado y 50% al crédito.",
        )
        c1, c2 = st.columns([1.2, 2.5])
        fecha = c1.text_input("Fecha del caso", value="31/12/2026", key="fecha_op_directa")
        igv_def = c2.checkbox(
            "Aplicar IGV 18% por defecto si la operación no lo menciona",
            value=False,
            key="chk_igv_op_directa",
        )

        b1, b2, _ = st.columns([1.35, 1.85, 1.3])
        if b1.button(
            "Clasificar operación",
            type="primary",
            key="btn_clasificar_directa",
            width="stretch",
        ):
            try:
                sesion = SesionCaso.crear_vacia(
                    titulo="Caso práctico PCGE",
                    fecha_caso=fecha,
                    igv_por_defecto=igv_def,
                )
                sesion.agregar_operacion_texto(
                    texto_op,
                    igv_por_defecto=igv_def,
                    motor=obtener_motor_ml(),
                )
                st.session_state["sesion_caso"] = sesion
                st.rerun()
            except ContabilidadError as err:
                st.error(str(err))

        if b2.button(
            "← Volver a Paso 1: Balance Inicial",
            key="btn_ir_ingreso_desde_conf",
            width="stretch",
        ):
            st.session_state["navegar_a"] = "ingreso"
            st.rerun()


def _limpiar_claves_editor_operaciones() -> None:
    """Limpia claves de widgets de operaciones al eliminar o reordenar para evitar desfaces."""
    prefijos = (
        "selector_operacion",
        "fila_sel_op_",
        "_pending_sel_op_",
        "editor_rev_op_",
        "editor_err_op_",
        "glosa_op_",
        "ed_cta_",
        "ed_monto_",
        "ed_lado_",
        "chk_aprender_",
    )
    for k in list(st.session_state.keys()):
        if any(k == p or k.startswith(p) for p in prefijos):
            st.session_state.pop(k, None)


def _render_barra_agregar_1_por_1(sesion: SesionCaso) -> None:
    """Barra fija para ingresar operaciones una por una después del Balance Inicial."""
    if st.session_state.pop("_limpiar_op_1a1", False):
        st.session_state["txt_nueva_op_1a1"] = ""
    sig_num = max((it.operacion.numero_original for it in sesion.items), default=0) + 1
    with st.container(border=True):
        c_txt, c_btn = st.columns([3.4, 1.1])
        nueva_op = c_txt.text_input(
            f"Ingresar Operación N° {sig_num}",
            key="txt_nueva_op_1a1",
            placeholder="Escribe aquí la siguiente operación (ej.: Se venden mercaderías por S/ 30 000 añadir IGV, costo S/ 12 000)...",
        )
        c_btn.write("")
        if c_btn.button(
            f"+ Clasificar Op. {sig_num}",
            type="primary",
            key="btn_agregar_op_1a1",
            width="stretch",
        ):
            try:
                sesion.agregar_operacion_texto(
                    nueva_op,
                    motor=obtener_motor_ml(),
                )
                st.session_state["_limpiar_op_1a1"] = True
                st.session_state["_sync_selector_op"] = True
                st.rerun()
            except ContabilidadError as err:
                st.error(str(err))


def render_vista_confirmacion() -> None:
    """Renderiza el Paso 2: operaciones 1 por 1, edición de 3 casilleros y Cuentas T en vivo."""
    if st.session_state.pop("_reset_editor_ops", False):
        _limpiar_claves_editor_operaciones()

    sesion: SesionCaso | None = st.session_state.get("sesion_caso")
    if sesion is None:
        _render_entrada_directa_vacia()
        return

    render_stepper(
        paso_activo=2,
        balance_ok=bool(sesion.balance_inicial_finalizado or sesion.saldos_iniciales),
        ops_confirmadas=sesion.total_confirmadas,
        estados_listos=sesion.estados_generados,
        titulo_sub=sesion.titulo,
    )

    if not sesion.items:
        if sesion.saldos_iniciales:
            tot_si = sum(
                (s.monto for s in sesion.saldos_iniciales if s.lado.value == "DEBE"),
                start=0,
            )
            st.success(
                f"✓ Balance Inicial listo ({len(sesion.saldos_iniciales)} cuentas cargadas · "
                f"Activo inicial S/ {tot_si:,.2f}). Ahora ingresa tus operaciones 1 por 1:"
            )
        _render_barra_agregar_1_por_1(sesion)
        if sesion.saldos_iniciales:
            st.markdown(
                '<div class="pcge-section-title">Cuentas T iniciales en el Mayor</div>',
                unsafe_allow_html=True,
            )
            render_cuentas_t(sesion.cuentas_t_en_vivo())
        return

    # Barra superior para agregar operaciones 1 por 1
    _render_barra_agregar_1_por_1(sesion)

    # Navegación, eliminación y cierre hacia Paso 3
    col_nav, col_del, col_all, col_fin = st.columns([2.1, 1.0, 1.1, 1.45])
    with col_nav:
        opciones = list(range(len(sesion.items)))
        indice = sesion.indice_actual if 0 <= sesion.indice_actual < len(sesion.items) else 0
        sel_prev = st.session_state.get("selector_operacion")
        if st.session_state.pop("_sync_selector_op", False) or sel_prev not in opciones:
            st.session_state["selector_operacion"] = indice
        seleccionado = st.selectbox(
            "Operación activa",
            options=opciones,
            index=indice,
            format_func=lambda i: (
                f"{_ICONOS_ESTADO[sesion.items[i].estado]} "
                f"Asiento N° {sesion.items[i].operacion.numero_original} ({sesion.items[i].estado.value}) · "
                f"{sesion.items[i].operacion.texto[:50]}"
            ),
            key="selector_operacion",
            label_visibility="collapsed",
        )
        if seleccionado != sesion.indice_actual:
            sesion.indice_actual = seleccionado

    with col_del:
        if col_del.button(
            "Eliminar op.",
            key=f"btn_eliminar_op_{sesion.indice_actual}",
            help="Elimina por completo esta operación de la lista",
            width="stretch",
        ):
            sesion.eliminar_operacion(sesion.indice_actual)
            st.session_state["_reset_editor_ops"] = True
            st.rerun()

    with col_all:
        faltan = max(0, sesion.total_m - sesion.total_confirmadas)
        if col_all.button(
            f"Confirmar todas ({faltan})",
            key="btn_confirmar_todas",
            disabled=(faltan == 0),
            width="stretch",
        ):
            cant = sesion.confirmar_todos_pendientes(
                motor=None,
                aprender=False,
            )
            if cant > 0:
                st.rerun()

    with col_fin:
        puede_finalizar = sesion.total_confirmadas > 0 and sesion.total_confirmadas == sesion.total_m
        if col_fin.button(
            "Generar Balance Final y Ratios →",
            type="primary" if puede_finalizar else "secondary",
            key="btn_generar_reportes_finales",
            disabled=not puede_finalizar,
            width="stretch",
        ):
            sesion.estados_generados = True
            st.session_state["navegar_a"] = "estados"
            st.rerun()

    item = sesion.items[sesion.indice_actual]
    idx = sesion.indice_actual

    if item.estado == EstadoOperacionUI.EXCLUIDA:
        st.info(
            f"La operación {item.operacion.simbolo_ref} fue marcada como **EXCLUIDA**. "
            "No lleva asiento ni afecta las Cuentas T, estados financieros o flujo de efectivo."
        )
        cuentas_t = sesion.cuentas_t_en_vivo()
        st.markdown(
            '<div class="pcge-section-title">Cuentas T actuales en el mayor</div>',
            unsafe_allow_html=True,
        )
        render_cuentas_t(cuentas_t)
        return

    editable = item.estado in {EstadoOperacionUI.PENDIENTE, EstadoOperacionUI.EDITANDO}
    subtitulo = obtener_subtitulo_fuente(item.fuente_prediccion, item.version_modelo)

    st.markdown(
        '<div class="pcge-op-header">'
        f'<div class="pcge-op-title">Confirmar asiento N° {item.operacion.numero_original} · '
        f"{html.escape(sesion.fecha_caso)}</div>"
        f'<div class="pcge-op-quote">«{html.escape(item.operacion.texto)}»</div>'
        f'<div class="pcge-op-source">{html.escape(subtitulo)}</div>'
        "</div>",
        unsafe_allow_html=True,
    )

    if item.estado == EstadoOperacionUI.CONFIRMADA:
        st.success("✓ Asiento confirmado y registrado. Puedes agregar otra operación arriba o generar los estados finales.")
    elif item.estado == EstadoOperacionUI.RECHAZADA:
        st.warning("Asiento cancelado. Pulsa 'Editar' o 'Restaurar' si deseas reactivarlo.")

    if item.confianza < UMBRAL_CONFIANZA_BAJA:
        st.warning(
            f"Confianza baja ({item.confianza:.0%}). Ajusta manualmente las líneas con Cuenta, Monto y Debe/Haber."
        )

    glosa_actual = st.session_state.get(f"glosa_op_{idx}", item.glosa_editable)
    validacion_previa = validar_filas_editadas(
        item.filas_editables,
        item.operacion.numero_original,
        glosa_actual,
    )
    vinetas = construir_explicacion_montos(item, validacion_previa.lineas_validas)
    vinetas_html = "".join(f"<li>{html.escape(v)}</li>" for v in vinetas)

    col_izq, col_der = st.columns([1.15, 1.0], gap="large")

    with col_izq:
        st.markdown(
            '<div class="pcge-section-title">De dónde sale cada monto</div>'
            f'<div class="pcge-explain-box"><ul>{vinetas_html}</ul></div>',
            unsafe_allow_html=True,
        )

        filas_actuales, validacion = render_asiento_editor(
            item,
            idx,
            glosa_actual,
            editable=editable,
        )
        if editable:
            item.filas_editables = filas_actuales

        with st.expander("Opciones avanzadas (glosa y detalle)", expanded=False):
            glosa_editada = st.text_input(
                "Glosa del asiento",
                value=item.glosa_editable,
                key=f"glosa_op_{idx}",
                disabled=not editable,
            )
            if editable:
                item.glosa_editable = glosa_editada
            for l in validacion.lineas_validas:
                st.caption(f"• {l.cuenta_codigo} {l.cuenta_nombre}: {l.explicacion_monto}")

    with col_der:
        st.markdown(
            '<div class="pcge-section-title">Cuentas T: así quedaría en el mayor (lo nuevo, en naranja)</div>',
            unsafe_allow_html=True,
        )
        ver_todas = st.checkbox(
            "Ver todas las cuentas del mayor",
            value=False,
            key="chk_ver_todas_cuentas_t",
        )
        cuentas_t = sesion.cuentas_t_en_vivo(
            indice_activo=idx if editable else None,
            lineas_borrador_precalculadas=validacion.lineas_validas if editable else None,
        )
        codigos_op = {l.cuenta_codigo for l in validacion.lineas_validas}
        filtro = None if (ver_todas or not codigos_op) else codigos_op
        render_cuentas_t(cuentas_t, cuentas_filtro=filtro)

    # Barra inferior idéntica a la foto
    st.divider()
    col_chk, col_btns = st.columns([1.35, 1.45])
    with col_chk:
        aprender_activo = st.checkbox(
            "Aprender de mis correcciones (así armaré mejor la próxima vez)",
            value=True,
            key=f"chk_aprender_{idx}",
            disabled=not editable,
        )
        if sesion.ultima_version_ml:
            v = sesion.ultima_version_ml
            st.caption(
                f"Modelo activo: **{v['version_tag']}** · "
                f"Precisión antes: {v['accuracy_antes']:.1%} → después: {v['accuracy_despues']:.1%}"
            )

    with col_btns:
        b_rest, b_edit, b_rech, b_conf = st.columns([0.9, 0.85, 0.95, 1.45])
        if b_rest.button("Restaurar", key=f"btn_restaurar_{idx}", width="stretch"):
            sesion.restaurar_sugerencia(idx)
            st.rerun()

        if b_edit.button("Editar", key=f"btn_editar_{idx}", width="stretch"):
            sesion.habilitar_edicion(idx)
            st.rerun()

        if b_rech.button("Cancelar", key=f"btn_rechazar_{idx}", width="stretch"):
            sesion.rechazar_operacion(idx)
            st.rerun()

        if b_conf.button(
            "Confirmar y registrar",
            type="primary",
            disabled=(not editable or not validacion.esta_cuadrado),
            key=f"btn_confirmar_{idx}",
            width="stretch",
        ):
            try:
                confirmado = sesion.confirmar_operacion(
                    idx,
                    filas_actuales,
                    item.glosa_editable,
                    motor=None,
                    aprender=False,
                )
                if aprender_activo:
                    aprender_en_segundo_plano(
                        obtener_motor_ml(),
                        texto_original=item.operacion.texto,
                        tipo_operacion=item.tipo_operacion,
                        asiento_confirmado=confirmado,
                        fue_editado=item.fue_editado,
                        actor=obtener_actor(),
                        sesion=sesion,
                    )
                st.rerun()
            except ContabilidadError as err:
                st.error(str(err))
