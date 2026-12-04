"""Vista de Ratios Financieros (redirige o muestra los 18 ratios estilizados)."""

from __future__ import annotations

from decimal import InvalidOperation
import re
import streamlit as st

from contabilidad.domain.exceptions import ContabilidadError
from contabilidad.engine.ratios import calcular_ratios_financieros
from contabilidad.ui.background import (
    calcular_huella_reportes,
    obtener_excel_bytes,
    obtener_pdf_bytes,
    precargar_exportaciones,
)
from contabilidad.ui.state import SesionCaso
from contabilidad.ui.views.estados_view import _render_ratios_html


def render_vista_ratios() -> None:
    """Muestra la clasificación de cuentas para ratios y las 5 tablas de análisis."""
    st.header("Ratios Financieros")
    sesion: SesionCaso | None = st.session_state.get("sesion_caso")
    if sesion is None or not sesion.items:
        st.info("Primero ingresa tu Balance Inicial y operaciones.")
        return

    if sesion.total_confirmadas < sesion.total_m:
        pendientes = sesion.total_m - sesion.total_confirmadas
        st.warning(
            f"Faltan confirmar **{pendientes}** operaciones antes de calcular los ratios financieros."
        )
        return

    cok_inicial = "" if sesion.cok_porcentaje is None else str(sesion.cok_porcentaje)
    cok_input = st.text_input(
        "COK % anual para comparar rentabilidad (opcional)",
        value=cok_inicial,
        key="input_cok_ratios",
    )

    huella = calcular_huella_reportes(sesion, cok_input)
    cache_rep = st.session_state.get("_cache_reportes_pcge")
    try:
        if isinstance(cache_rep, tuple) and len(cache_rep) == 3 and cache_rep[0] == huella:
            _, paquete, reporte = cache_rep
        else:
            paquete = sesion.generar_paquete_estados()
            reporte = calcular_ratios_financieros(
                paquete,
                cok_porcentaje=cok_input.strip() or None,
            )
            st.session_state["_cache_reportes_pcge"] = (huella, paquete, reporte)
        precargar_exportaciones(huella, paquete, reporte)
    except (ContabilidadError, ValueError, InvalidOperation) as err:
        st.error(f"No se pudieron calcular los ratios: {err}")
        return

    base_nombre = re.sub(r"[^a-zA-Z0-9_-]+", "_", sesion.titulo).strip("_") or "contabilidad"
    b_dl1, b_dl2, _ = st.columns([1.3, 1.5, 1.5])
    b_dl1.download_button(
        label="Exportar a Excel (.xlsx)",
        data=lambda: obtener_excel_bytes(huella, paquete, reporte),
        file_name=base_nombre + ".xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        key="btn_exportar_excel_ratios",
        on_click="ignore",
        width="stretch",
    )
    b_dl2.download_button(
        label="Descargar Informe PDF (solución completa)",
        data=lambda: obtener_pdf_bytes(huella, paquete, reporte),
        file_name=base_nombre + "_solucion.pdf",
        mime="application/pdf",
        type="primary",
        key="btn_exportar_pdf_ratios",
        on_click="ignore",
        width="stretch",
    )

    _render_ratios_html(reporte)
