"""Vista 4: Historial local de ejercicios resueltos con consulta completa de estados y asientos."""

from __future__ import annotations

from decimal import Decimal
import html
import re

import streamlit as st

from contabilidad.db.autorizacion import Actor
from contabilidad.db.database import DatabaseManager
from contabilidad.db.repositories import HistorialRepository
from contabilidad.domain.exceptions import ContabilidadError, PermisoDenegado
from contabilidad.domain.permisos import Permiso, Rol
from contabilidad.engine.ratios import calcular_ratios_financieros
from contabilidad.ui.background import (
    calcular_huella_reportes,
    obtener_excel_bytes,
    obtener_pdf_bytes,
    precargar_exportaciones,
)
from contabilidad.ui.components.cuentas_t_view import render_cuentas_t
from contabilidad.ui.sesion_usuario import obtener_actor, requiere_permiso
from contabilidad.ui.state import SesionCaso
from contabilidad.ui.tipo_cambio_ui import render_aviso_equivalente, render_selector_equivalente
from contabilidad.ui.theme import render_kpi_cards, render_tabla_balance_html
from contabilidad.ui.views.estados_view import (
    _render_egp_html,
    _render_flujo_html,
    _render_ratios_html,
)


def _obtener_repo_historial() -> HistorialRepository:
    return HistorialRepository(DatabaseManager())


def guardar_sesion_en_historial(
    sesion: SesionCaso,
    *,
    activo_final: Decimal,
    resultado_ejercicio: Decimal,
    actor: Actor | None,
) -> int:
    """Persiste o actualiza el ejercicio actual en SQLite y guarda su ID en la sesión.

    Si la sesión es una copia revisada de otro ejercicio (``historial_origen_id``), el título queda como
    '<título> (rev. de #N)'. El primer guardado inserta una fila nueva (historial_id es None) y las
    siguientes actualizan esa fila, que el servicio reconoce como creada por esta sesión de login.
    """
    repo = _obtener_repo_historial()
    titulo = sesion.titulo
    if sesion.historial_origen_id is not None:
        sufijo = f" (rev. de #{sesion.historial_origen_id})"
        if not titulo.endswith(sufijo):
            titulo += sufijo
    nuevo_id = repo.guardar_ejercicio(
        actor=actor,
        titulo=titulo,
        empresa=sesion.empresa,
        periodo=sesion.periodo,
        fecha_caso=sesion.fecha_caso,
        total_operaciones=sesion.total_confirmadas,
        activo_final=float(activo_final),
        resultado_ejercicio=float(resultado_ejercicio),
        sesion_json=sesion.model_dump_json(),
        registro_id=sesion.historial_id,
    )
    sesion.historial_id = nuevo_id
    return nuevo_id


def render_vista_historial() -> None:
    """Muestra el historial de ejercicios guardados y permite inspeccionar todo su detalle."""
    if st.session_state.pop("_reset_hist_sel", False):
        st.session_state.pop("sel_historial_id", None)
        st.session_state.pop("_cache_historial_pcge", None)

    st.markdown(
        '<div class="pcge-hero">'
        "<div>"
        '<div class="pcge-hero-title">Historial de Ejercicios</div>'
        '<div class="pcge-hero-sub">Consulta tus balances iniciales, asientos, libro mayor, balance final, EGP, flujo y ratios</div>'
        "</div>"
        '<div class="pcge-hero-pill">Almacenamiento local · SQLite</div>'
        "</div>",
        unsafe_allow_html=True,
    )

    repo = _obtener_repo_historial()
    actor = obtener_actor()
    ejercicios = repo.listar_ejercicios()

    if not ejercicios:
        st.info(
            "Todavía no hay ejercicios guardados en el historial. "
            "Cuando generes el Balance Final y los reportes de un ejercicio, se guardará automáticamente aquí."
        )
        return

    # Tabla resumen de ejercicios guardados
    filas_resumen = [
        {
            "ID": e.id,
            "Título": e.titulo,
            "Empresa": e.empresa or "—",
            "Fecha cierre": e.fecha_caso or "—",
            "Asientos": e.total_operaciones,
            "Activo Final (S/)": f"{e.activo_final:,.2f}",
            "Resultado (S/)": f"{e.resultado_ejercicio:,.2f}",
            "Guardado": e.created_at,
        }
        for e in ejercicios
    ]
    st.dataframe(filas_resumen, width="stretch", hide_index=True)

    mapa_ej = {e.id: e for e in ejercicios}
    ids = [e.id for e in ejercicios]
    if st.session_state.get("sel_historial_id") not in mapa_ej:
        st.session_state["sel_historial_id"] = ids[0]

    c_sel, c_open, c_del = st.columns([2.4, 1.15, 0.95])
    ej_id = c_sel.selectbox(
        "Selecciona un ejercicio para ver todo el detalle",
        options=ids,
        format_func=lambda i: (
            f"#{i} · {mapa_ej[i].titulo}"
            f"{' (' + mapa_ej[i].empresa + ')' if mapa_ej[i].empresa else ''}"
            f" — {mapa_ej[i].total_operaciones} asientos · {mapa_ej[i].created_at}"
        ),
        key="sel_historial_id",
    )
    registro = mapa_ej[ej_id]

    try:
        sesion_hist = SesionCaso.model_validate_json(registro.sesion_json)
        sesion_hist.historial_id = registro.id
    except Exception as err:
        st.error(f"No se pudo leer el ejercicio guardado #{registro.id}: {err}")
        return

    es_admin = actor is not None and actor.rol == Rol.ADMIN.value
    c_open.write("")
    if c_open.button("Cargar para editar", type="primary", key="btn_hist_cargar", width="stretch"):
        if not es_admin:
            # Política (a): el empleado nunca modifica un ejercicio previo; trabaja sobre una copia.
            sesion_hist.historial_id = None
            sesion_hist.historial_origen_id = registro.id
        st.session_state["sesion_caso"] = sesion_hist
        st.session_state["saldos_editor_data"] = [
            {
                "descripcion": s.descripcion,
                "cuenta_codigo": s.cuenta_codigo,
                "monto": float(s.monto),
                "explicacion": s.explicacion,
            }
            for s in sesion_hist.saldos_iniciales
        ]
        st.session_state["input_titulo"] = sesion_hist.titulo
        st.session_state["input_empresa"] = sesion_hist.empresa
        st.session_state["input_periodo"] = sesion_hist.periodo
        st.session_state["input_fecha_inicial"] = sesion_hist.fecha_inicial
        st.session_state["input_fecha_caso"] = sesion_hist.fecha_caso
        st.session_state["navegar_a"] = "confirmacion"
        st.rerun()

    c_del.write("")
    if requiere_permiso(Permiso.HISTORIAL_ELIMINAR):
        if c_del.button("Eliminar", key="btn_hist_eliminar", width="stretch"):
            try:
                repo.eliminar_ejercicio(registro.id, actor=actor)
            except PermisoDenegado as err:
                st.error(str(err))
            else:
                st.session_state["_reset_hist_sel"] = True
                st.rerun()
    else:
        c_del.caption("Eliminar: solo administrador")

    if not es_admin:
        st.caption(
            f"Al cargar este ejercicio se guardará como un ejercicio nuevo; "
            f"el original #{registro.id} no se modifica."
        )

    st.divider()

    c_eq, _c_eq_libre = st.columns([1.1, 2.8])
    with c_eq:
        tipo_cambio = render_selector_equivalente()

    try:
        cok_str = "" if sesion_hist.cok_porcentaje is None else str(sesion_hist.cok_porcentaje)
        huella = f"hist_{registro.id}_{calcular_huella_reportes(sesion_hist, cok_str)}"
        cache_h = st.session_state.get("_cache_historial_pcge")
        if isinstance(cache_h, tuple) and len(cache_h) == 3 and cache_h[0] == huella:
            _, paquete, reporte_ratios = cache_h
        else:
            paquete = sesion_hist.generar_paquete_estados()
            reporte_ratios = calcular_ratios_financieros(
                paquete,
                cok_porcentaje=cok_str or None,
            )
            st.session_state["_cache_historial_pcge"] = (huella, paquete, reporte_ratios)
        precargar_exportaciones(huella, paquete, reporte_ratios, tipo_cambio)
    except ContabilidadError as err:
        st.error(f"Este ejercicio guardado no tiene los estados completos: {err}")
        return

    base_nombre = re.sub(r"[^a-zA-Z0-9_-]+", "_", sesion_hist.titulo).strip("_") or f"ejercicio_{registro.id}"
    d1, d2, _ = st.columns([1.3, 1.5, 1.8])
    d1.download_button(
        label="Exportar Excel (.xlsx)",
        data=lambda: obtener_excel_bytes(huella, paquete, reporte_ratios, tipo_cambio),
        file_name=f"{base_nombre}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        key=f"btn_hist_xlsx_{registro.id}",
        on_click="ignore",
        width="stretch",
    )
    d2.download_button(
        label="Descargar Informe PDF",
        data=lambda: obtener_pdf_bytes(huella, paquete, reporte_ratios, tipo_cambio),
        file_name=f"{base_nombre}_solucion.pdf",
        mime="application/pdf",
        type="primary",
        key=f"btn_hist_pdf_{registro.id}",
        on_click="ignore",
        width="stretch",
    )

    res_egp = paquete.egp.utilidad_del_ejercicio
    rc_ratio = reporte_ratios.obtener("RC")
    render_kpi_cards(
        [
            (
                "Activo Total Final",
                f"S/ {paquete.balance_final.total_activo:,.2f}",
                f"Pasivo + Pt: S/ {paquete.balance_final.total_pasivo + paquete.balance_final.total_patrimonio:,.2f}",
                "ok",
            ),
            (
                "Resultado del Ejercicio",
                f"S/ {res_egp:,.2f}",
                "Utilidad" if res_egp >= Decimal("0.00") else "Pérdida",
                "ok" if res_egp >= Decimal("0.00") else "warn",
            ),
            (
                "Saldo Final de Caja (10)",
                f"S/ {paquete.flujo_efectivo.saldo_final:,.2f}",
                f"Operación: S/ {paquete.flujo_efectivo.operacion.saldo:,.2f}",
                "base",
            ),
            (
                "Razón Circulante",
                rc_ratio.resultado_texto,
                "Óptimo: 1,5 < RC < 2,0",
                "ok" if rc_ratio.cumple_optimo else "warn",
            ),
        ]
    )

    if tipo_cambio is not None:
        render_aviso_equivalente(
            tipo_cambio,
            [
                ("Activo total final", paquete.balance_final.total_activo),
                ("Resultado del ejercicio", res_egp),
                ("Saldo final de caja", paquete.flujo_efectivo.saldo_final),
            ],
        )

    tabs = st.tabs(
        [
            "Balance Final",
            "Balance Inicial",
            "Asientos de Diario",
            "Ganancias y Pérdidas",
            "Flujo de Efectivo",
            "Ratios Financieros",
            "Libro Mayor (Cuentas T)",
        ]
    )

    with tabs[0]:
        st.subheader(f"Balance Final{' al ' + sesion_hist.fecha_caso if sesion_hist.fecha_caso else ''}")
        render_tabla_balance_html(paquete.balance_final, tipo_cambio)

    with tabs[1]:
        st.subheader(f"Balance Inicial{' al ' + sesion_hist.fecha_inicial if sesion_hist.fecha_inicial else ''}")
        render_tabla_balance_html(paquete.balance_inicial)

    with tabs[2]:
        st.subheader(f"Asientos de Diario ({len(paquete.asientos)} asientos)")
        for asiento in paquete.asientos:
            with st.expander(f"Asiento {asiento.referencia} – {asiento.glosa}", expanded=True):
                filas_a = [
                    (
                        f"<tr><td>{html.escape(l.cuenta_codigo)}</td>"
                        f"<td>{html.escape(l.cuenta_nombre)}</td>"
                        f'<td class="num">{f"{l.debe:,.2f}" if l.debe > 0 else ""}</td>'
                        f'<td class="num">{f"{l.haber:,.2f}" if l.haber > 0 else ""}</td></tr>'
                    )
                    for l in asiento.lineas
                ]
                st.markdown(
                    '<div class="pcge-fin-wrap"><table class="pcge-fin-table">'
                    "<thead><tr><th>Cód.</th><th>Cuenta</th><th class='num'>Debe</th><th class='num'>Haber</th></tr></thead>"
                    f"<tbody>{''.join(filas_a)}</tbody></table></div>",
                    unsafe_allow_html=True,
                )

    with tabs[3]:
        st.subheader("Estado de Ganancias y Pérdidas")
        _render_egp_html(paquete.egp, tipo_cambio)

    with tabs[4]:
        st.subheader("Estado de Flujo de Efectivo")
        _render_flujo_html(paquete.flujo_efectivo, tipo_cambio)

    with tabs[5]:
        _render_ratios_html(reporte_ratios)

    with tabs[6]:
        st.subheader("Libro Mayor (Cuentas T)")
        render_cuentas_t(paquete.libro_mayor.cuentas_t)
