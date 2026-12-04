"""Sistema visual moderno, stepper de 3 pasos y tablas financieras HTML estilizadas."""

from __future__ import annotations

from decimal import Decimal
import html
from typing import TYPE_CHECKING

import streamlit as st

if TYPE_CHECKING:
    from contabilidad.engine.statements import BalanceGeneral

_CSS_PCGE = """
<style>
/* Ocultar chrome web/internet de Streamlit manteniendo visible el botón de barra lateral */
#MainMenu,
footer,
[data-testid="stDecoration"],
[data-testid="stStatusWidget"],
[data-testid="stDeployButton"],
[data-testid="stToolbarActions"],
[data-testid="stMainMenu"] {
    display: none !important;
    visibility: hidden !important;
}

header[data-testid="stHeader"] {
    background: transparent !important;
    height: 2.8rem !important;
}

/* Asegurar que el botón para volver a abrir la barra lateral siempre se vea */
[data-testid="stExpandSidebarButton"],
[data-testid="collapsedControl"] {
    display: flex !important;
    visibility: visible !important;
    opacity: 1 !important;
    z-index: 99999 !important;
}

[data-testid="stExpandSidebarButton"] button,
[data-testid="collapsedControl"] button {
    background: #153652 !important;
    color: #ffffff !important;
    border: 1px solid #1b4965 !important;
    border-radius: 8px !important;
    box-shadow: 0 2px 8px rgba(13, 37, 61, 0.2) !important;
}

[data-testid="stExpandSidebarButton"] svg,
[data-testid="collapsedControl"] svg {
    fill: #ffffff !important;
    color: #ffffff !important;
}

html, body, [class*="css"] {
    font-family: "Segoe UI Variable", "Segoe UI", -apple-system, BlinkMacSystemFont, sans-serif !important;
}

.stApp {
    background: #f4f7fb;
}

.block-container {
    padding-top: 0.75rem !important;
    padding-bottom: 1.6rem !important;
    max-width: 1460px;
}

/* Barra lateral estilo app nativa de escritorio */
section[data-testid="stSidebar"] {
    background: linear-gradient(180deg, #0d2236 0%, #153652 100%) !important;
    border-right: 1px solid rgba(255, 255, 255, 0.08);
}

section[data-testid="stSidebar"] * {
    color: #e6eef8;
}

section[data-testid="stSidebar"] hr {
    border-color: rgba(255, 255, 255, 0.14) !important;
}

section[data-testid="stSidebar"] div[role="radiogroup"] > label {
    background: rgba(255, 255, 255, 0.05);
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 10px;
    padding: 0.45rem 0.7rem !important;
    margin-bottom: 0.35rem;
    transition: background 0.12s ease, border-color 0.12s ease;
}

section[data-testid="stSidebar"] div[role="radiogroup"] > label:hover {
    background: rgba(255, 255, 255, 0.12);
    border-color: rgba(255, 255, 255, 0.22);
}

section[data-testid="stSidebar"] div.stButton > button {
    background: rgba(255, 255, 255, 0.12) !important;
    color: #ffffff !important;
    border: 1px solid rgba(255, 255, 255, 0.24) !important;
}

section[data-testid="stSidebar"] div.stButton > button:hover {
    background: rgba(255, 255, 255, 0.2) !important;
}

.pcge-side-brand {
    background: rgba(255, 255, 255, 0.07);
    border: 1px solid rgba(255, 255, 255, 0.12);
    border-radius: 12px;
    padding: 0.75rem 0.9rem;
    margin-bottom: 0.85rem;
}

.pcge-side-title {
    font-size: 1.08rem;
    font-weight: 700;
    color: #ffffff !important;
    letter-spacing: -0.01em;
}

.pcge-side-sub {
    font-size: 0.74rem;
    color: #b9d1ea !important;
    margin-top: 0.12rem;
}

/* Botones e inputs nativos */
div.stButton > button,
div.stDownloadButton > button {
    border-radius: 9px !important;
    font-weight: 600 !important;
    transition: transform 0.1s ease, box-shadow 0.12s ease !important;
}

div.stButton > button:hover,
div.stDownloadButton > button:hover {
    transform: translateY(-1px);
    box-shadow: 0 4px 12px rgba(27, 73, 101, 0.14);
}

/* Contenedores con borde limpio */
[data-testid="stVerticalBlockBorderWrapper"] {
    background: #ffffff;
    border-radius: 12px !important;
    border-color: #dbe4ef !important;
    box-shadow: 0 2px 8px rgba(15, 23, 42, 0.03);
}

/* Pestañas limpias estilo escritorio */
button[data-baseweb="tab"] {
    font-weight: 600 !important;
    border-radius: 8px 8px 0 0 !important;
}

/* Hero superior */
.pcge-hero {
    background: linear-gradient(135deg, #0d253d 0%, #184463 62%, #245e85 100%);
    color: #ffffff;
    border-radius: 14px;
    padding: 0.95rem 1.3rem;
    margin-bottom: 0.75rem;
    box-shadow: 0 6px 18px rgba(13, 37, 61, 0.16);
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.6rem;
}

.pcge-hero-title {
    font-size: 1.28rem;
    font-weight: 700;
    margin: 0;
    letter-spacing: -0.01em;
}

.pcge-hero-sub {
    font-size: 0.84rem;
    color: #dbeafe;
    margin: 0.15rem 0 0 0;
}

.pcge-hero-pill {
    background: rgba(255, 255, 255, 0.14);
    border: 1px solid rgba(255, 255, 255, 0.25);
    color: #ffffff;
    border-radius: 999px;
    padding: 0.25rem 0.75rem;
    font-size: 0.78rem;
    font-weight: 600;
}

/* Stepper horizontal de 3 pasos */
.pcge-stepper {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 0.65rem;
    margin-bottom: 1rem;
}

@media (max-width: 780px) {
    .pcge-stepper {
        grid-template-columns: 1fr;
    }
}

.pcge-step {
    display: flex;
    align-items: center;
    gap: 0.65rem;
    background: #ffffff;
    border: 1px solid #d4dde8;
    border-radius: 10px;
    padding: 0.55rem 0.85rem;
    box-shadow: 0 1px 4px rgba(15, 23, 42, 0.04);
}

.pcge-step.active {
    border-color: #1b4965;
    background: #f0f6fc;
    box-shadow: 0 2px 8px rgba(27, 73, 101, 0.12);
}

.pcge-step.done {
    border-color: #2e7d32;
    background: #f3faf4;
}

.pcge-step-num {
    width: 28px;
    height: 28px;
    border-radius: 999px;
    display: flex;
    align-items: center;
    justify-content: center;
    font-weight: 700;
    font-size: 0.82rem;
    flex-shrink: 0;
    background: #e2e8f0;
    color: #475569;
}

.pcge-step.active .pcge-step-num {
    background: #1b4965;
    color: #ffffff;
}

.pcge-step.done .pcge-step-num {
    background: #2e7d32;
    color: #ffffff;
}

.pcge-step-title {
    font-size: 0.86rem;
    font-weight: 700;
    color: #0f172a;
    line-height: 1.2;
}

.pcge-step-desc {
    font-size: 0.74rem;
    color: #64748b;
    margin-top: 0.1rem;
}

/* Tarjetas KPI */
.pcge-kpi-grid {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 0.75rem;
    margin: 0.65rem 0 0.95rem 0;
}

@media (max-width: 960px) {
    .pcge-kpi-grid {
        grid-template-columns: repeat(2, minmax(0, 1fr));
    }
}

.pcge-kpi-card {
    background: #ffffff;
    border: 1px solid #d4dde8;
    border-top: 3px solid #1b4965;
    border-radius: 10px;
    padding: 0.7rem 0.9rem;
    box-shadow: 0 2px 6px rgba(15, 23, 42, 0.05);
    transition: transform 0.14s ease, box-shadow 0.14s ease;
}

.pcge-kpi-card:hover {
    transform: translateY(-2px);
    box-shadow: 0 6px 14px rgba(15, 23, 42, 0.08);
}

.pcge-kpi-card.ok { border-top-color: #2e7d32; }
.pcge-kpi-card.warn { border-top-color: #c85a00; }
.pcge-kpi-card.err { border-top-color: #c62828; }

.pcge-kpi-label {
    font-size: 0.75rem;
    font-weight: 600;
    color: #64748b;
    text-transform: uppercase;
    letter-spacing: 0.03em;
}

.pcge-kpi-value {
    font-size: 1.25rem;
    font-weight: 700;
    color: #0f172a;
    font-variant-numeric: tabular-nums;
    margin: 0.18rem 0 0.1rem 0;
}

.pcge-kpi-sub {
    font-size: 0.76rem;
    color: #475569;
}

/* Tablas financieras modernas estilo informe */
.pcge-fin-wrap {
    background: #ffffff;
    border: 1px solid #cbd5e1;
    border-radius: 8px;
    overflow: hidden;
    margin-bottom: 0.75rem;
    box-shadow: 0 1px 4px rgba(15, 23, 42, 0.04);
}

.pcge-fin-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 0.86rem;
    color: #1e293b;
}

.pcge-fin-table thead th {
    background: #1b4965;
    color: #ffffff;
    font-weight: 600;
    padding: 0.5rem 0.75rem;
    text-align: left;
}

.pcge-fin-table thead th.num,
.pcge-fin-table tbody td.num {
    text-align: right;
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
}

.pcge-fin-table thead th.cen,
.pcge-fin-table tbody td.cen {
    text-align: center;
    white-space: nowrap;
}

.pcge-fin-table tbody td {
    padding: 0.42rem 0.75rem;
    border-bottom: 1px solid #eef2f6;
}

.pcge-fin-table tbody tr.sec-head td {
    background: #eef4fa;
    color: #1b4965;
    font-weight: 700;
    font-size: 0.81rem;
    text-transform: uppercase;
    letter-spacing: 0.03em;
    border-top: 1px solid #cbd5e1;
    border-bottom: 1px solid #cbd5e1;
}

.pcge-fin-table tbody tr.sub-row td {
    background: #f8fafc;
    font-weight: 700;
    border-top: 1px solid #94a3b8;
    border-bottom: 1px solid #cbd5e1;
}

.pcge-fin-table tbody tr.grand-row td {
    background: #e6eff8;
    color: #0f2d4a;
    font-weight: 700;
    border-top: 1.5px solid #1b4965;
    border-bottom: 1.5px solid #1b4965;
}

/* Pills */
.pcge-pill {
    display: inline-block;
    padding: 0.14rem 0.55rem;
    border-radius: 999px;
    font-size: 0.74rem;
    font-weight: 700;
}
.pcge-pill-ok { background: #dcfce7; color: #166534; }
.pcge-pill-no { background: #fee2e2; color: #991b1b; }
.pcge-pill-na { background: #f1f5f9; color: #475569; }

/* Encabezado de operación y bloque didáctico */
.pcge-op-header {
    margin-bottom: 0.45rem;
}

.pcge-op-title {
    font-size: 1.48rem;
    font-weight: 700;
    color: #1b4965;
    margin: 0 0 0.2rem 0;
    line-height: 1.25;
}

.pcge-op-quote {
    font-size: 0.96rem;
    color: #1e293b;
    margin: 0 0 0.15rem 0;
}

.pcge-op-source {
    font-size: 0.85rem;
    color: #64748b;
    margin: 0 0 0.55rem 0;
}

.pcge-section-title {
    font-size: 0.95rem;
    font-weight: 700;
    color: #1b4965;
    margin: 0.35rem 0 0.4rem 0;
}

.pcge-explain-box {
    background-color: #ffffff;
    border: 1px solid #d4dde8;
    border-left: 4px solid #1b4965;
    border-radius: 6px;
    padding: 0.65rem 0.95rem;
    margin-bottom: 0.7rem;
    font-size: 0.87rem;
    color: #1f2937;
    line-height: 1.45;
    box-shadow: 0 1px 4px rgba(15, 23, 42, 0.04);
}

.pcge-explain-box ul {
    margin: 0;
    padding-left: 1.15rem;
}

.pcge-explain-box li {
    margin-bottom: 0.22rem;
}

.pcge-explain-box li:last-child {
    margin-bottom: 0;
}

/* Tabla de asiento estilo libro diario clásico */
.pcge-journal-wrap {
    background: #ffffff;
    border: 1px solid #c9d5e3;
    border-radius: 6px;
    overflow: hidden;
    margin-bottom: 0.65rem;
    box-shadow: 0 1px 4px rgba(15, 23, 42, 0.04);
}

.pcge-journal-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 0.87rem;
    color: #1a2433;
}

.pcge-journal-table thead th {
    background-color: #1b4965;
    color: #ffffff;
    font-weight: 600;
    padding: 0.48rem 0.65rem;
    border-bottom: 1px solid #163a52;
    text-align: left;
}

.pcge-journal-table thead th.num,
.pcge-journal-table tbody td.num {
    text-align: right;
    font-variant-numeric: tabular-nums;
    width: 112px;
    white-space: nowrap;
}

.pcge-journal-table thead th.cod,
.pcge-journal-table tbody td.cod {
    text-align: center;
    width: 68px;
    white-space: nowrap;
}

.pcge-journal-table tbody tr:nth-child(odd) {
    background-color: #ffffff;
}

.pcge-journal-table tbody tr:nth-child(even) {
    background-color: #f4f7fb;
}

.pcge-journal-table tbody tr.selected {
    background-color: #dceaf8 !important;
    font-weight: 600;
}

.pcge-journal-table tbody td {
    padding: 0.36rem 0.65rem;
    border-bottom: 1px solid #e5ecf4;
}

/* Barra de totales y estado de cuadre */
.pcge-status-bar {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 0.42rem 0.65rem;
    margin: 0.35rem 0 0.35rem 0;
    font-size: 0.92rem;
    background: #ffffff;
    border: 1px solid #d4dde8;
    border-radius: 6px;
}

.pcge-totals {
    color: #1a2433;
    font-weight: 700;
    font-variant-numeric: tabular-nums;
}

.pcge-totals span {
    margin-right: 1.15rem;
}

.pcge-badge-ok {
    color: #2e7d32;
    font-weight: 700;
}

.pcge-badge-err {
    color: #c62828;
    font-weight: 700;
}

/* Panel derecho: Cuentas T en rejilla */
.pcge-t-panel {
    background-color: #ffffff;
    border: 1px solid #d4dde8;
    border-radius: 8px;
    padding: 0.75rem;
    max-height: 600px;
    overflow-y: auto;
    box-shadow: 0 1px 4px rgba(15, 23, 42, 0.04);
}

.pcge-t-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 0.7rem;
}

@media (max-width: 900px) {
    .pcge-t-grid {
        grid-template-columns: 1fr;
    }
}

.pcge-t-card {
    background-color: #ffffff;
    border: 1px solid #a9bed4;
    border-radius: 4px;
    overflow: hidden;
    font-size: 0.82rem;
    color: #1a2433;
    transition: box-shadow 0.15s ease, transform 0.15s ease;
}

.pcge-t-card:hover {
    box-shadow: 0 3px 10px rgba(27, 73, 101, 0.12);
    transform: translateY(-1px);
}

.pcge-t-head {
    background-color: #d6e6f5;
    color: #1b4965;
    font-weight: 700;
    text-align: center;
    padding: 0.35rem 0.45rem;
    border-bottom: 1px solid #9db2c7;
    line-height: 1.25;
}

.pcge-t-body {
    width: 100%;
    border-collapse: collapse;
    table-layout: fixed;
    font-variant-numeric: tabular-nums;
}

.pcge-t-body td {
    padding: 0.16rem 0.38rem;
    vertical-align: middle;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}

.pcge-t-body td.t-ref-d {
    width: 22%;
    text-align: left;
    color: #475569;
}

.pcge-t-body td.t-amt-d {
    width: 28%;
    text-align: right;
    border-right: 1px solid #9db2c7;
}

.pcge-t-body td.t-ref-h {
    width: 22%;
    text-align: left;
    padding-left: 0.45rem;
    color: #475569;
}

.pcge-t-body td.t-amt-h {
    width: 28%;
    text-align: right;
}

.pcge-t-draft {
    color: #c85a00 !important;
    font-weight: 700;
}

.pcge-t-subtotals td {
    border-top: 1px solid #9db2c7;
    padding: 0.22rem 0.38rem;
    font-weight: 700;
    background-color: #f8fafd;
}

.pcge-t-subtotals td.t-sub-d {
    text-align: right;
    border-right: 1px solid #9db2c7;
}

.pcge-t-subtotals td.t-sub-h {
    text-align: right;
}

.pcge-t-saldo {
    text-align: center;
    font-weight: 700;
    color: #1b4965;
    padding: 0.22rem 0.4rem 0.3rem 0.4rem;
    background-color: #f8fafd;
    border-top: 1px solid #e5ecf4;
}
</style>
"""


def inyectar_estilos_pcge() -> None:
    """Inyecta el CSS moderno del sistema contable en Streamlit."""
    st.markdown(_CSS_PCGE, unsafe_allow_html=True)


def render_stepper(
    paso_activo: int,
    balance_ok: bool,
    ops_confirmadas: int,
    estados_listos: bool,
    titulo_sub: str = "",
) -> None:
    """Renderiza el encabezado hero y el flujo visual de 3 pasos."""
    pill = html.escape(titulo_sub) if titulo_sub else "Aplicación de escritorio · PCGE Perú"
    st.markdown(
        '<div class="pcge-hero">'
        "<div>"
        '<div class="pcge-hero-title">Contabilidad Financiera PCGE</div>'
        '<div class="pcge-hero-sub">Balance Inicial → Operaciones 1 por 1 → Balance Final, EGP, Flujo y Ratios</div>'
        "</div>"
        f'<div class="pcge-hero-pill">{pill}</div>'
        "</div>",
        unsafe_allow_html=True,
    )

    pasos = [
        (
            1,
            "Balance Inicial",
            "Completado" if balance_ok else "Ingresa cuenta por cuenta",
            "done" if (balance_ok and paso_activo != 1) else ("active" if paso_activo == 1 else "pending"),
        ),
        (
            2,
            "Operaciones 1 por 1",
            f"{ops_confirmadas} confirmada(s)" if ops_confirmadas else "Clasifica, edita y cuadra",
            "active"
            if paso_activo == 2
            else ("done" if (ops_confirmadas > 0 and paso_activo > 2) else "pending"),
        ),
        (
            3,
            "Estados y Ratios",
            "Reportes generados" if estados_listos else "Generación manual al cerrar",
            "active" if paso_activo == 3 else ("done" if estados_listos else "pending"),
        ),
    ]

    tarjetas_html: list[str] = []
    for num, titulo, desc, cls_estado in pasos:
        icono = "✓" if cls_estado == "done" else str(num)
        tarjetas_html.append(
            f'<div class="pcge-step {cls_estado}">'
            f'<div class="pcge-step-num">{icono}</div>'
            "<div>"
            f'<div class="pcge-step-title">{html.escape(titulo)}</div>'
            f'<div class="pcge-step-desc">{html.escape(desc)}</div>'
            "</div></div>"
        )

    st.markdown(
        f'<div class="pcge-stepper">{"".join(tarjetas_html)}</div>',
        unsafe_allow_html=True,
    )


def render_kpi_cards(tarjetas: list[tuple[str, str, str, str]]) -> None:
    """Renderiza tarjetas KPI modernas (etiqueta, valor, subtitulo, variante ok/warn/err/base)."""
    bloques: list[str] = []
    for label, valor, sub, variante in tarjetas:
        cls_var = f" {variante}" if variante in {"ok", "warn", "err"} else ""
        bloques.append(
            f'<div class="pcge-kpi-card{cls_var}">'
            f'<div class="pcge-kpi-label">{html.escape(label)}</div>'
            f'<div class="pcge-kpi-value">{html.escape(valor)}</div>'
            f'<div class="pcge-kpi-sub">{html.escape(sub)}</div>'
            "</div>"
        )
    st.markdown(
        f'<div class="pcge-kpi-grid">{"".join(bloques)}</div>',
        unsafe_allow_html=True,
    )


def _fmt_fin(monto: Decimal) -> str:
    return f"{monto:,.2f}" if monto >= Decimal("0.00") else f"({abs(monto):,.2f})"


def render_tabla_balance_html(balance: BalanceGeneral) -> None:
    """Dibuja un Balance General en formato tabla financiera limpia con subtotales."""
    filas: list[str] = []

    filas.append('<tr class="sec-head"><td colspan="2">Activo</td></tr>')
    for l in balance.activos:
        etiq = f"{l.cuenta_codigo} {l.cuenta_nombre}"
        if l.nota and not l.nota.startswith("Cuenta correctora"):
            etiq += f" ({l.nota})"
        filas.append(f'<tr><td>{html.escape(etiq)}</td><td class="num">{_fmt_fin(l.monto)}</td></tr>')
    filas.append(
        f'<tr class="sub-row"><td>Total activo</td><td class="num">{_fmt_fin(balance.total_activo)}</td></tr>'
    )

    filas.append('<tr class="sec-head"><td colspan="2">Pasivo</td></tr>')
    for l in balance.pasivos:
        etiq = f"{l.cuenta_codigo} {l.cuenta_nombre}"
        filas.append(f'<tr><td>{html.escape(etiq)}</td><td class="num">{_fmt_fin(l.monto)}</td></tr>')
    filas.append(
        f'<tr class="sub-row"><td>Total pasivo</td><td class="num">{_fmt_fin(balance.total_pasivo)}</td></tr>'
    )

    filas.append('<tr class="sec-head"><td colspan="2">Patrimonio</td></tr>')
    for l in balance.patrimonio:
        etiq = f"{l.cuenta_codigo} {l.cuenta_nombre}"
        if l.nota and balance.titulo == "Balance Final":
            etiq += f" ({l.nota})"
        filas.append(f'<tr><td>{html.escape(etiq)}</td><td class="num">{_fmt_fin(l.monto)}</td></tr>')
    filas.append(
        f'<tr class="sub-row"><td>Total patrimonio</td><td class="num">{_fmt_fin(balance.total_patrimonio)}</td></tr>'
    )
    filas.append(
        f'<tr class="grand-row"><td>Total pasivo y patrimonio</td>'
        f'<td class="num">{_fmt_fin(balance.total_pasivo + balance.total_patrimonio)}</td></tr>'
    )

    st.markdown(
        '<div class="pcge-fin-wrap"><table class="pcge-fin-table">'
        "<thead><tr><th>Partida</th><th class='num'>Importe (S/)</th></tr></thead>"
        f"<tbody>{''.join(filas)}</tbody>"
        "</table></div>",
        unsafe_allow_html=True,
    )
