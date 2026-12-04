"""Vista 3: Gestión de aprendizaje ML, métricas, memoria y control de versiones."""

from __future__ import annotations

import streamlit as st

from contabilidad.domain.exceptions import PermisoDenegado
from contabilidad.domain.permisos import Permiso
from contabilidad.ui.background import obtener_motor_ml
from contabilidad.ui.sesion_usuario import obtener_actor, requiere_permiso


def render_vista_aprendizaje() -> None:
    """Muestra ejemplos memorizados, métricas antes/después y rollback/reset del modelo."""
    st.header("5. Aprendizaje Automático y Versiones")
    motor = obtener_motor_ml()

    activa = motor.obtener_version_activa()
    ejemplos = motor.listar_ejemplos()
    versiones = motor.listar_versiones()

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Versión activa", activa.version_tag)
    m2.metric("Correcciones aprendidas", sum(1 for e in ejemplos if e.fue_corregido))
    m3.metric("Precisión antes", f"{activa.accuracy_antes:.1%}")
    m4.metric("Precisión después", f"{activa.accuracy_despues:.1%}")

    actor = obtener_actor()
    # Los botones restringidos NO se renderizan para el empleado (no hay widget que manipular).
    if requiere_permiso(Permiso.ML_RESTAURAR_VERSION) and requiere_permiso(Permiso.ML_RESET):
        c_btn1, c_btn2 = st.columns(2)
        if c_btn1.button("Restaurar versión anterior", key="btn_rollback_ml", width="stretch"):
            try:
                restaurada = motor.restaurar_version_anterior(actor=actor)
                st.success(f"Se restauró la versión {restaurada.version_tag}.")
                st.rerun()
            except PermisoDenegado as err:
                st.error(str(err))
            except (ValueError, OSError) as err:
                st.error(f"No se pudo restaurar la versión anterior: {err}")

        if c_btn2.button("Borrar aprendizaje (reset a v000)", key="btn_reset_ml", width="stretch"):
            try:
                base = motor.borrar_aprendizaje(actor=actor)
                st.warning(f"Aprendizaje borrado. Modelo restaurado a {base.version_tag}.")
                st.rerun()
            except PermisoDenegado as err:
                st.error(str(err))
            except (ValueError, OSError) as err:
                st.error(f"No se pudo borrar el aprendizaje: {err}")
    else:
        st.caption("Restaurar versiones y borrar el aprendizaje: solo administrador.")

    st.subheader("Memoria prioritaria de correcciones del usuario")
    if ejemplos:
        filas_ej = [
            {
                "ID": e.id,
                "Tipo": e.tipo_operacion,
                "Corregido": "Sí" if e.fue_corregido else "No",
                "Peso": e.peso,
                "Texto original": e.texto_original,
                "Texto normalizado": e.texto_normalizado,
            }
            for e in ejemplos
        ]
        st.dataframe(filas_ej, width="stretch", hide_index=True)
    else:
        st.info("Aún no hay correcciones guardadas en la memoria del usuario.")

    st.subheader("Historial de versiones del modelo")
    filas_ver = [
        {
            "Versión": v.version_tag,
            "Activa": "✅" if v.es_activa else "",
            "Ejemplos": v.num_ejemplos_total,
            "Correcciones": v.num_correcciones,
            "Acc. Antes": f"{v.accuracy_antes:.1%}",
            "Acc. Después": f"{v.accuracy_despues:.1%}",
            "Notas": v.notas,
            "Fecha": v.created_at,
        }
        for v in versiones
    ]
    st.dataframe(filas_ver, width="stretch", hide_index=True)
