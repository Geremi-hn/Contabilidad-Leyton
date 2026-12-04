"""Vista 1: Armado del Balance Inicial cuenta por cuenta y preparación del caso."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
import html
from typing import Any

import streamlit as st

from contabilidad.domain.exceptions import ContabilidadError
from contabilidad.domain.pcge import LadoContable, obtener_catalogo
from contabilidad.engine.accounting import construir_saldos_iniciales, redondear_moneda
from contabilidad.nlp.balance_parser import parsear_balance_inicial_texto
from contabilidad.nlp.splitter import parsear_excluidas, separar_enunciado
from contabilidad.ui.background import obtener_motor_ml
from contabilidad.ui.state import SesionCaso
from contabilidad.ui.theme import render_stepper


def _limpiar_items_saldos(raw: Any) -> list[dict[str, Any]]:
    filas = list(raw.to_dict(orient="records")) if hasattr(raw, "to_dict") else list(raw or [])
    limpios: list[dict[str, Any]] = []
    for f in filas:
        codigo = str(f.get("cuenta_codigo") or "").strip()
        desc = str(f.get("descripcion") or "").strip()
        monto = f.get("monto") or 0
        if not codigo and not desc and float(monto) == 0.0:
            continue
        limpios.append(
            {
                "descripcion": desc or f"Cuenta {codigo}",
                "cuenta_codigo": codigo,
                "monto": str(monto),
                "explicacion": str(f.get("explicacion") or "Dato del balance inicial"),
            }
        )
    return limpios


def _render_preview_balance_inicial(
    items_saldos: list[dict[str, Any]],
    despejar_capital: bool,
) -> None:
    """Dibuja la vista previa en vivo del Balance Inicial cuenta por cuenta."""
    if not items_saldos:
        st.info("Agrega tus cuentas del Balance Inicial a la izquierda para ver cómo va cuadrando aquí.")
        return

    catalogo = obtener_catalogo()
    activos: list[tuple[str, str, Decimal]] = []
    pasivos: list[tuple[str, str, Decimal]] = []
    patrimonio: list[tuple[str, str, Decimal]] = []
    errores: list[str] = []

    for idx, item in enumerate(items_saldos):
        cod = str(item.get("cuenta_codigo") or "").strip()
        try:
            cta = catalogo.validar_para_saldo_inicial(cod)
            monto = redondear_moneda(item.get("monto") or 0)
            if monto <= Decimal("0.00"):
                continue
        except (ContabilidadError, ValueError, InvalidOperation) as err:
            errores.append(f"Cuenta '{cod}': {err}")
            continue

        letra = chr(65 + idx) if idx < 26 else f"A{idx - 25}"
        etiq = f"{cta.codigo} {item.get('descripcion') or cta.nombre} ({letra})"
        if cta.es_correctora:
            activos.append((cta.codigo, etiq, -monto))
        elif cta.elemento in {1, 2, 3}:
            activos.append((cta.codigo, etiq, monto))
        elif cta.elemento == 4:
            pasivos.append((cta.codigo, etiq, monto))
        elif cta.elemento == 5:
            patrimonio.append((cta.codigo, etiq, monto))

    tot_act = sum((m for _, _, m in activos), Decimal("0.00"))
    tot_pas = sum((m for _, _, m in pasivos), Decimal("0.00"))
    tot_pat = sum((m for _, _, m in patrimonio), Decimal("0.00"))

    if despejar_capital and tot_act > (tot_pas + tot_pat):
        cap_despejado = tot_act - (tot_pas + tot_pat)
        patrimonio.append(("50", "50 Capital social (despejado automáticamente)", cap_despejado))
        tot_pat += cap_despejado

    tot_pp = tot_pas + tot_pat
    dif = tot_act - tot_pp

    def _fmt(v: Decimal) -> str:
        return f"{v:,.2f}" if v >= Decimal("0.00") else f"({abs(v):,.2f})"

    filas: list[str] = ['<tr class="sec-head"><td colspan="2">Activo</td></tr>']
    for _, etiq, m in activos:
        filas.append(f'<tr><td>{html.escape(etiq)}</td><td class="num">{_fmt(m)}</td></tr>')
    filas.append(f'<tr class="sub-row"><td>Total activo</td><td class="num">{_fmt(tot_act)}</td></tr>')

    filas.append('<tr class="sec-head"><td colspan="2">Pasivo</td></tr>')
    for _, etiq, m in pasivos:
        filas.append(f'<tr><td>{html.escape(etiq)}</td><td class="num">{_fmt(m)}</td></tr>')
    filas.append(f'<tr class="sub-row"><td>Total pasivo</td><td class="num">{_fmt(tot_pas)}</td></tr>')

    filas.append('<tr class="sec-head"><td colspan="2">Patrimonio</td></tr>')
    for _, etiq, m in patrimonio:
        filas.append(f'<tr><td>{html.escape(etiq)}</td><td class="num">{_fmt(m)}</td></tr>')
    filas.append(f'<tr class="sub-row"><td>Total patrimonio</td><td class="num">{_fmt(tot_pat)}</td></tr>')
    filas.append(f'<tr class="grand-row"><td>Total pasivo y patrimonio</td><td class="num">{_fmt(tot_pp)}</td></tr>')

    st.markdown(
        '<div class="pcge-fin-wrap"><table class="pcge-fin-table">'
        "<thead><tr><th>Partida</th><th class='num'>Importe (S/)</th></tr></thead>"
        f"<tbody>{''.join(filas)}</tbody>"
        "</table></div>",
        unsafe_allow_html=True,
    )

    for e in errores:
        st.error(e)

    if not errores and tot_act > Decimal("0.00") and dif == Decimal("0.00"):
        st.success(f"✓ Balance Inicial cuadrado: Activo S/ {tot_act:,.2f} = Pasivo + Patrimonio S/ {tot_pp:,.2f}")
    elif tot_act > Decimal("0.00") or tot_pp > Decimal("0.00"):
        st.warning(
            f"Balance Inicial aún no cuadra: Activo S/ {tot_act:,.2f} vs "
            f"Pasivo + Patrimonio S/ {tot_pp:,.2f} (diferencia S/ {abs(dif):,.2f})."
        )


def render_vista_ingreso() -> None:
    """Renderiza el Paso 1: Balance Inicial cuenta por cuenta y carga opcional en lote."""
    sesion_actual: SesionCaso | None = st.session_state.get("sesion_caso")
    render_stepper(
        paso_activo=1,
        balance_ok=bool(sesion_actual and sesion_actual.balance_inicial_finalizado),
        ops_confirmadas=sesion_actual.total_confirmadas if sesion_actual else 0,
        estados_listos=bool(sesion_actual and sesion_actual.estados_generados),
        titulo_sub=sesion_actual.titulo if sesion_actual else "Paso 1 · Balance Inicial",
    )

    if "input_titulo" not in st.session_state:
        st.session_state["input_titulo"] = "Caso práctico PCGE"
    if "input_empresa" not in st.session_state:
        st.session_state["input_empresa"] = ""
    if "input_periodo" not in st.session_state:
        st.session_state["input_periodo"] = ""
    if "input_fecha_inicial" not in st.session_state:
        st.session_state["input_fecha_inicial"] = "31/12/20XX"
    if "input_fecha_caso" not in st.session_state:
        st.session_state["input_fecha_caso"] = "31/12/2026"
    if "input_meses_periodo" not in st.session_state:
        st.session_state["input_meses_periodo"] = 1
    if "input_ir" not in st.session_state:
        st.session_state["input_ir"] = ""
    if "input_cok" not in st.session_state:
        st.session_state["input_cok"] = ""
    if "input_enunciado" not in st.session_state:
        st.session_state["input_enunciado"] = ""
    if "input_excluidas" not in st.session_state:
        st.session_state["input_excluidas"] = ""
    if "saldos_editor_data" not in st.session_state:
        st.session_state["saldos_editor_data"] = []
    if "chk_despejar_capital" not in st.session_state:
        st.session_state["chk_despejar_capital"] = True

    # Datos generales del caso y acceso rápido sin Balance Inicial
    col_exp, col_direct = st.columns([3.3, 1.3], gap="medium")
    with col_exp:
        with st.expander("Datos del ejercicio (título, fechas, periodo e impuestos)", expanded=False):
            col_t1, col_t2, col_t3 = st.columns([2.0, 1.5, 1.2])
            col_t1.text_input("Título del caso", key="input_titulo")
            col_t2.text_input("Empresa / Curso", key="input_empresa")
            col_t3.text_input("Periodo", key="input_periodo")

            col_f1, col_f2, col_f3, col_f4, col_f5 = st.columns([1.1, 1.1, 0.85, 0.9, 0.9])
            col_f1.text_input("Fecha Balance Inicial", key="input_fecha_inicial")
            col_f2.text_input("Fecha Balance Final", key="input_fecha_caso")
            col_f3.number_input("Meses", min_value=1, max_value=12, step=1, key="input_meses_periodo")
            col_f4.text_input("Imp. Renta %", key="input_ir", placeholder="Ej.: 30")
            col_f5.text_input("COK % anual", key="input_cok", placeholder="Ej.: 12.5")
    with col_direct:
        if st.button("Ir directo a Operación 1 →", key="btn_ir_confirmacion_directa", width="stretch"):
            st.session_state["navegar_a"] = "confirmacion"
            st.rerun()

    titulo = str(st.session_state.get("input_titulo") or "Caso práctico PCGE")
    empresa = str(st.session_state.get("input_empresa") or "")
    periodo = str(st.session_state.get("input_periodo") or "")
    fecha_inicial = str(st.session_state.get("input_fecha_inicial") or "")
    fecha_caso = str(st.session_state.get("input_fecha_caso") or "31/12/2026")
    meses_periodo = int(st.session_state.get("input_meses_periodo") or 1)
    ir_texto = str(st.session_state.get("input_ir") or "")
    cok_texto = str(st.session_state.get("input_cok") or "")

    # Sección protagonista: Balance Inicial cuenta por cuenta
    st.markdown(
        '<div class="pcge-section-title">1. Arma tu Balance Inicial cuenta por cuenta</div>',
        unsafe_allow_html=True,
    )

    col_izq, col_der = st.columns([1.05, 1.15], gap="large")

    with col_izq:
        with st.container(border=True):
            st.markdown("**Agregar cuenta al Balance Inicial**")
            c1, c2, c3 = st.columns([0.8, 1.5, 1.0])
            cod_bi = c1.text_input("Cuenta (cód.)", key="bi_cod_nuevo", placeholder="Ej.: 10", max_chars=4)
            desc_bi = c2.text_input("Descripción (opcional)", key="bi_desc_nuevo", placeholder="Auto por código")
            monto_bi = c3.number_input("Monto (S/)", min_value=0.0, step=100.0, format="%.2f", key="bi_monto_nuevo")

            b_add, b_paste, b_clear = st.columns([1.2, 1.4, 0.9])
            if b_add.button("+ Agregar cuenta", type="primary", key="btn_agregar_cuenta_bi", width="stretch"):
                try:
                    cuenta = obtener_catalogo().validar_para_saldo_inicial(cod_bi.strip())
                    monto_dec = redondear_moneda(monto_bi)
                    if monto_dec <= Decimal("0.00"):
                        st.error("El monto debe ser mayor a 0.00.")
                    else:
                        nueva = {
                            "descripcion": desc_bi.strip() or cuenta.nombre,
                            "cuenta_codigo": cuenta.codigo,
                            "monto": float(monto_dec),
                            "explicacion": "Dato del enunciado",
                        }
                        st.session_state["saldos_editor_data"] = list(st.session_state["saldos_editor_data"]) + [nueva]
                        if cuenta.codigo == "50":
                            st.session_state["chk_despejar_capital"] = False
                        st.rerun()
                except (ContabilidadError, ValueError, InvalidOperation) as err:
                    st.error(str(err))

            with b_paste.popover("Pegar desde Word/PDF", width="stretch"):
                texto_bi = st.text_area(
                    "Pega aquí las filas de tu Balance Inicial",
                    height=130,
                    key="txt_pegar_balance_inicial",
                    placeholder="10 Efectivo 85.000   42 CxP comerciales 10.000\n20 Mercaderías 35.000",
                )
                if st.button("Importar Balance", key="btn_importar_bi", type="primary"):
                    try:
                        importados = parsear_balance_inicial_texto(texto_bi)
                        st.session_state["saldos_editor_data"] = importados
                        tiene_50 = any(str(f.get("cuenta_codigo")) == "50" for f in importados)
                        st.session_state["chk_despejar_capital"] = not tiene_50
                        st.rerun()
                    except ContabilidadError as err:
                        st.error(str(err))

            if b_clear.button("Limpiar", key="btn_limpiar_bi", width="stretch"):
                st.session_state["saldos_editor_data"] = []
                st.rerun()

        # Tabla editable y control de eliminación de filas
        saldos_raw = st.data_editor(
            st.session_state["saldos_editor_data"],
            key="editor_saldos_iniciales",
            num_rows="dynamic",
            width="stretch",
            column_config={
                "descripcion": st.column_config.TextColumn("Descripción", width="medium"),
                "cuenta_codigo": st.column_config.TextColumn("Cuenta", width="small"),
                "monto": st.column_config.NumberColumn("Monto (S/)", min_value=0.0, step=0.01, format="%.2f"),
                "explicacion": st.column_config.TextColumn("Origen", width="medium"),
            },
            hide_index=True,
        )
        items_saldos_actuales = _limpiar_items_saldos(saldos_raw)

        despejar_capital = st.checkbox(
            "Despejar Capital (50) automáticamente si falta = Activo − Pasivo",
            key="chk_despejar_capital",
        )

        # Botón principal para cerrar Balance Inicial y pasar a ingresar operaciones 1 por 1
        if st.button(
            "Finalizar Balance Inicial e ir a Operaciones (1 por 1) →",
            type="primary",
            key="btn_finalizar_bi",
            width="stretch",
        ):
            try:
                ya_tiene_50 = any(str(f.get("cuenta_codigo")) == "50" for f in items_saldos_actuales)
                saldos_validados = (
                    construir_saldos_iniciales(
                        items_saldos_actuales,
                        despejar_capital=(despejar_capital and not ya_tiene_50),
                    )
                    if items_saldos_actuales
                    else []
                )
                sesion_nueva = SesionCaso.crear_vacia(
                    titulo=titulo,
                    fecha_caso=fecha_caso,
                    saldos_iniciales=saldos_validados,
                    empresa=empresa,
                    periodo=periodo,
                    fecha_inicial=fecha_inicial,
                    meses_periodo=meses_periodo,
                    tasa_ir_porcentaje=ir_texto or None,
                    cok_porcentaje=cok_texto or None,
                    balance_inicial_finalizado=True,
                )
                st.session_state["sesion_caso"] = sesion_nueva
                st.session_state["navegar_a"] = "confirmacion"
                st.rerun()
            except (ContabilidadError, ValueError, InvalidOperation) as err:
                st.error(f"Revisa el Balance Inicial: {err}")

    with col_der:
        st.markdown("**Vista previa en vivo del Balance Inicial**")
        _render_preview_balance_inicial(items_saldos_actuales, despejar_capital)

    # Opción secundaria: pegar enunciado completo en lote
    with st.expander("Opcional: cargar un enunciado completo con varias operaciones de golpe", expanded=False):
        enunciado = st.text_area(
            "Enunciado de operaciones (opcional)",
            height=150,
            key="input_enunciado",
            placeholder="Ejemplo:\n① Se compra mercaderías por S/ 1,000 añadir IGV...",
        )
        col1, col2 = st.columns([1.5, 2.0])
        texto_excluidas = col1.text_input(
            "Operaciones excluidas (opcional)",
            key="input_excluidas",
            placeholder="Ej.: ③ o 8-10",
        )
        igv_por_defecto = col2.checkbox(
            "Aplicar IGV 18% por defecto si no se menciona",
            value=False,
            key="chk_igv_defecto",
        )

        if enunciado.strip():
            try:
                exc_nums = parsear_excluidas(texto_excluidas)
                ops_preview = separar_enunciado(enunciado, excluidas=exc_nums)
                n = len(ops_preview)
                e = sum(1 for o in ops_preview if o.excluida)
                st.info(f"Detectadas **{n}** operaciones | Excluidas: **{e}** | Asientos esperados: **{n - e}**")
            except ContabilidadError as err:
                st.warning(f"Revisa la numeración o exclusiones: {err}")

        if st.button("Procesar enunciado e ir a confirmación", key="btn_procesar_caso"):
            try:
                ya_tiene_50 = any(str(f.get("cuenta_codigo")) == "50" for f in items_saldos_actuales)
                sesion = SesionCaso.cargar_desde_enunciado(
                    titulo=titulo,
                    enunciado=enunciado,
                    empresa=empresa,
                    periodo=periodo,
                    fecha_inicial=fecha_inicial,
                    fecha_caso=fecha_caso,
                    meses_periodo=meses_periodo,
                    tasa_ir_porcentaje=ir_texto or None,
                    texto_excluidas=texto_excluidas,
                    items_saldos_iniciales=items_saldos_actuales or None,
                    despejar_capital=(despejar_capital and bool(items_saldos_actuales) and not ya_tiene_50),
                    igv_por_defecto=igv_por_defecto,
                    cok_porcentaje=cok_texto or None,
                    motor=obtener_motor_ml(),
                )
                st.session_state["sesion_caso"] = sesion
                st.session_state["navegar_a"] = "confirmacion"
                st.rerun()
            except (ContabilidadError, ValueError, InvalidOperation) as err:
                st.error(f"Error al procesar el caso: {err}")
