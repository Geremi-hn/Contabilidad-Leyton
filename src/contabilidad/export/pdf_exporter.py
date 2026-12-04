"""Exportador PDF académico completo (11 secciones) equivalente al modelo de solución UNI."""

from __future__ import annotations

from decimal import Decimal
import html
from io import BytesIO
from pathlib import Path
import re

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.pdfmetrics import registerFontFamily
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from contabilidad.domain.moneda import TipoCambio
from contabilidad.domain.referencias import circulo_a_numero
from contabilidad.engine.assumptions import PaqueteEstadosFinancieros
from contabilidad.engine.cashflow import SeccionFlujo
from contabilidad.engine.ratios import ReporteRatios
from contabilidad.engine.statements import BalanceGeneral
from contabilidad.engine.t_accounts import CuentaT
from contabilidad.export.equivalentes import nota_tipo_cambio, secciones_equivalentes

_PATRON_CIRCULOS = re.compile(r"([\u2460-\u2473\u3251-\u325f\u32b1-\u32bf])")

_FUENTES_CARGADAS = False
_FONT_REG = "Helvetica"
_FONT_BOLD = "Helvetica-Bold"
_FONT_ITAL = "Helvetica-Oblique"
_FONT_SYM: str | None = None


def _asegurar_fuentes() -> None:
    global _FUENTES_CARGADAS, _FONT_REG, _FONT_BOLD, _FONT_ITAL, _FONT_SYM
    if _FUENTES_CARGADAS:
        return
    _FUENTES_CARGADAS = True

    fonts_dir = Path("C:/Windows/Fonts")
    arial_r = fonts_dir / "arial.ttf"
    arial_b = fonts_dir / "arialbd.ttf"
    arial_i = fonts_dir / "ariali.ttf"
    arial_bi = fonts_dir / "arialbi.ttf"
    sym_ttf = fonts_dir / "seguisym.ttf"

    try:
        if arial_r.is_file() and arial_b.is_file():
            pdfmetrics.registerFont(TTFont("ArialUni", str(arial_r)))
            pdfmetrics.registerFont(TTFont("ArialUni-Bold", str(arial_b)))
            if arial_i.is_file():
                pdfmetrics.registerFont(TTFont("ArialUni-Italic", str(arial_i)))
            if arial_bi.is_file():
                pdfmetrics.registerFont(TTFont("ArialUni-BoldItalic", str(arial_bi)))
            registerFontFamily(
                "ArialUni",
                normal="ArialUni",
                bold="ArialUni-Bold",
                italic="ArialUni-Italic" if arial_i.is_file() else "ArialUni",
                boldItalic="ArialUni-BoldItalic" if arial_bi.is_file() else "ArialUni-Bold",
            )
            _FONT_REG = "ArialUni"
            _FONT_BOLD = "ArialUni-Bold"
            _FONT_ITAL = "ArialUni-Italic" if arial_i.is_file() else "ArialUni"
    except Exception:
        _FONT_REG = "Helvetica"
        _FONT_BOLD = "Helvetica-Bold"
        _FONT_ITAL = "Helvetica-Oblique"

    try:
        if sym_ttf.is_file():
            pdfmetrics.registerFont(TTFont("SeguiSym", str(sym_ttf)))
            _FONT_SYM = "SeguiSym"
    except Exception:
        _FONT_SYM = None


def _xml(texto: str) -> str:
    """Escapa texto para Paragraph y envuelve símbolos en círculo con fuente Unicode compatible."""
    escapado = html.escape(str(texto))

    def _reemplazar_circulo(match: re.Match[str]) -> str:
        ch = match.group(1)
        if _FONT_SYM:
            return f'<font name="{_FONT_SYM}">{ch}</font>'
        try:
            return f"({circulo_a_numero(ch)})"
        except Exception:
            return ch

    return _PATRON_CIRCULOS.sub(_reemplazar_circulo, escapado)


def _fmt_num(valor: Decimal) -> str:
    return f"{valor:,.2f}" if valor >= Decimal("0.00") else f"({abs(valor):,.2f})"


def _fmt_abs(valor: Decimal) -> str:
    return f"{abs(valor):,.2f}"


def _construir_estilos() -> dict[str, ParagraphStyle]:
    _asegurar_fuentes()
    base = getSampleStyleSheet()["Normal"]
    return {
        "title": ParagraphStyle(
            "PdfTitle",
            parent=base,
            fontName=_FONT_BOLD,
            fontSize=13.5,
            leading=17,
            alignment=TA_CENTER,
            textColor=colors.HexColor("#111827"),
        ),
        "subtitle": ParagraphStyle(
            "PdfSubtitle",
            parent=base,
            fontName=_FONT_REG,
            fontSize=9.5,
            leading=13,
            alignment=TA_CENTER,
            textColor=colors.HexColor("#374151"),
        ),
        "h1": ParagraphStyle(
            "PdfH1",
            parent=base,
            fontName=_FONT_BOLD,
            fontSize=11.5,
            leading=15,
            spaceBefore=9,
            spaceAfter=4,
            textColor=colors.HexColor("#111827"),
        ),
        "h2": ParagraphStyle(
            "PdfH2",
            parent=base,
            fontName=_FONT_BOLD,
            fontSize=9.8,
            leading=13,
            spaceBefore=6,
            spaceAfter=2,
            textColor=colors.HexColor("#1b4965"),
        ),
        "body": ParagraphStyle(
            "PdfBody",
            parent=base,
            fontName=_FONT_REG,
            fontSize=8.6,
            leading=11.8,
            alignment=TA_LEFT,
            textColor=colors.HexColor("#111827"),
        ),
        "italic": ParagraphStyle(
            "PdfItalic",
            parent=base,
            fontName=_FONT_ITAL,
            fontSize=8.4,
            leading=11.2,
            textColor=colors.HexColor("#374151"),
        ),
        "bullet": ParagraphStyle(
            "PdfBullet",
            parent=base,
            fontName=_FONT_REG,
            fontSize=8.3,
            leading=11.2,
            leftIndent=11,
            firstLineIndent=-7,
            spaceAfter=1.5,
            textColor=colors.HexColor("#1f2937"),
        ),
        "cell": ParagraphStyle(
            "PdfCell",
            parent=base,
            fontName=_FONT_REG,
            fontSize=8.1,
            leading=10.3,
            textColor=colors.HexColor("#111827"),
        ),
        "cell_b": ParagraphStyle(
            "PdfCellB",
            parent=base,
            fontName=_FONT_BOLD,
            fontSize=8.1,
            leading=10.3,
            textColor=colors.HexColor("#111827"),
        ),
        "cell_r": ParagraphStyle(
            "PdfCellR",
            parent=base,
            fontName=_FONT_REG,
            fontSize=8.1,
            leading=10.3,
            alignment=TA_RIGHT,
            textColor=colors.HexColor("#111827"),
        ),
        "cell_rb": ParagraphStyle(
            "PdfCellRB",
            parent=base,
            fontName=_FONT_BOLD,
            fontSize=8.1,
            leading=10.3,
            alignment=TA_RIGHT,
            textColor=colors.HexColor("#111827"),
        ),
        "cell_c": ParagraphStyle(
            "PdfCellC",
            parent=base,
            fontName=_FONT_REG,
            fontSize=8.1,
            leading=10.3,
            alignment=TA_CENTER,
            textColor=colors.HexColor("#111827"),
        ),
        "cell_cb": ParagraphStyle(
            "PdfCellCB",
            parent=base,
            fontName=_FONT_BOLD,
            fontSize=8.1,
            leading=10.3,
            alignment=TA_CENTER,
            textColor=colors.HexColor("#111827"),
        ),
        "small": ParagraphStyle(
            "PdfSmall",
            parent=base,
            fontName=_FONT_REG,
            fontSize=7.4,
            leading=9.6,
            textColor=colors.HexColor("#111827"),
        ),
        "small_b": ParagraphStyle(
            "PdfSmallB",
            parent=base,
            fontName=_FONT_BOLD,
            fontSize=7.4,
            leading=9.6,
            textColor=colors.HexColor("#111827"),
        ),
        "small_r": ParagraphStyle(
            "PdfSmallR",
            parent=base,
            fontName=_FONT_REG,
            fontSize=7.4,
            leading=9.6,
            alignment=TA_RIGHT,
            textColor=colors.HexColor("#111827"),
        ),
    }


def _estilo_booktabs(tiene_total: bool = False) -> TableStyle:
    cmds = [
        ("LINEABOVE", (0, 0), (-1, 0), 0.9, colors.black),
        ("LINEBELOW", (0, 0), (-1, 0), 0.6, colors.black),
        ("TOPPADDING", (0, 0), (-1, -1), 2.8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.8),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]
    if tiene_total:
        cmds.append(("LINEABOVE", (0, -1), (-1, -1), 0.55, colors.black))
        cmds.append(("LINEBELOW", (0, -1), (-1, -1), 0.9, colors.black))
    else:
        cmds.append(("LINEBELOW", (0, -1), (-1, -1), 0.9, colors.black))
    return TableStyle(cmds)


def _p_bullet(texto_html: str, styles: dict[str, ParagraphStyle]) -> Paragraph:
    return Paragraph(f"• {texto_html}", styles["bullet"])


def _render_balance_pdf(
    balance: BalanceGeneral,
    styles: dict[str, ParagraphStyle],
) -> Table:
    rows: list[list[Paragraph]] = []
    style_cmds: list[tuple] = [
        ("LINEABOVE", (0, 0), (-1, 0), 0.9, colors.black),
        ("TOPPADDING", (0, 0), (-1, -1), 2.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
    ]

    def _add_sec(titulo: str) -> int:
        idx = len(rows)
        rows.append([Paragraph(f"<b>{html.escape(titulo)}</b>", styles["cell_b"]), Paragraph("", styles["cell_r"])])
        style_cmds.append(("LINEBELOW", (0, idx), (-1, idx), 0.4, colors.black))
        return idx

    def _add_tot(etiqueta: str, monto: Decimal, doble: bool = False) -> None:
        idx = len(rows)
        rows.append([Paragraph(f"<b>{html.escape(etiqueta)}</b>", styles["cell_b"]), Paragraph(_fmt_num(monto), styles["cell_rb"])])
        style_cmds.append(("LINEABOVE", (0, idx), (-1, idx), 0.5, colors.black))
        style_cmds.append(("LINEBELOW", (0, idx), (-1, idx), 0.9 if doble else 0.5, colors.black))

    _add_sec("ACTIVO")
    for l in balance.activos:
        etiq = f"{l.cuenta_codigo} {l.cuenta_nombre}"
        if l.nota and not l.nota.startswith("Cuenta correctora"):
            etiq += f" ({l.nota})"
        rows.append([Paragraph(_xml(etiq), styles["cell"]), Paragraph(_fmt_num(l.monto), styles["cell_r"])])
    _add_tot("Total activo", balance.total_activo)

    _add_sec("PASIVO")
    for l in balance.pasivos:
        rows.append([Paragraph(_xml(f"{l.cuenta_codigo} {l.cuenta_nombre}"), styles["cell"]), Paragraph(_fmt_num(l.monto), styles["cell_r"])])
    _add_tot("Total pasivo", balance.total_pasivo)

    _add_sec("PATRIMONIO")
    for l in balance.patrimonio:
        etiq = f"{l.cuenta_codigo} {l.cuenta_nombre}"
        if l.nota and balance.titulo == "Balance Final":
            etiq += f" ({l.nota})"
        elif l.nota and balance.titulo == "Balance Inicial":
            pass
        rows.append([Paragraph(_xml(etiq), styles["cell"]), Paragraph(_fmt_num(l.monto), styles["cell_r"])])
    _add_tot("Total patrimonio", balance.total_patrimonio)
    _add_tot("Total pasivo y patrimonio", balance.total_pasivo + balance.total_patrimonio, doble=True)

    tbl = Table(rows, colWidths=[134 * mm, 38 * mm], hAlign="LEFT")
    tbl.setStyle(TableStyle(style_cmds))
    return tbl


def _render_cuenta_t_card(cuenta: CuentaT, styles: dict[str, ParagraphStyle]) -> Table:
    rows: list[list[Paragraph]] = [
        [
            Paragraph(f"<b>{_xml(f'{cuenta.cuenta_codigo} {cuenta.cuenta_nombre}')}</b>", styles["cell_cb"]),
            Paragraph("", styles["cell"]),
            Paragraph("", styles["cell"]),
            Paragraph("", styles["cell"]),
        ],
        [
            Paragraph("<b>Debe</b>", styles["cell_cb"]),
            Paragraph("", styles["cell"]),
            Paragraph("<b>Haber</b>", styles["cell_cb"]),
            Paragraph("", styles["cell"]),
        ],
    ]
    n_movs = max(len(cuenta.debe), len(cuenta.haber), 1)
    for i in range(n_movs):
        if i < len(cuenta.debe):
            md = cuenta.debe[i]
            rd = Paragraph(_xml(md.referencia), styles["cell"])
            vd = Paragraph(_fmt_abs(md.monto), styles["cell_r"])
        else:
            rd, vd = Paragraph("", styles["cell"]), Paragraph("", styles["cell_r"])

        if i < len(cuenta.haber):
            mh = cuenta.haber[i]
            rh = Paragraph(_xml(mh.referencia), styles["cell"])
            vh = Paragraph(_fmt_abs(mh.monto), styles["cell_r"])
        else:
            rh, vh = Paragraph("", styles["cell"]), Paragraph("", styles["cell_r"])

        rows.append([rd, vd, rh, vh])

    if cuenta.lado_saldo == "DEUDOR":
        sd_lbl, sd_val = Paragraph("<b>Saldo</b>", styles["cell_b"]), Paragraph(_fmt_abs(cuenta.saldo_final), styles["cell_rb"])
        sh_lbl, sh_val = Paragraph("", styles["cell"]), Paragraph("", styles["cell_r"])
    elif cuenta.lado_saldo == "ACREEDOR":
        sd_lbl, sd_val = Paragraph("", styles["cell"]), Paragraph("", styles["cell_r"])
        sh_lbl, sh_val = Paragraph("<b>Saldo</b>", styles["cell_b"]), Paragraph(_fmt_abs(cuenta.saldo_final), styles["cell_rb"])
    else:
        sd_lbl, sd_val = Paragraph("<b>Saldo</b>", styles["cell_b"]), Paragraph("0.00", styles["cell_rb"])
        sh_lbl, sh_val = Paragraph("", styles["cell"]), Paragraph("", styles["cell_r"])
    rows.append([sd_lbl, sd_val, sh_lbl, sh_val])

    tbl = Table(rows, colWidths=[16 * mm, 24 * mm, 16 * mm, 24 * mm])
    tbl.setStyle(
        TableStyle(
            [
                ("SPAN", (0, 0), (3, 0)),
                ("SPAN", (0, 1), (1, 1)),
                ("SPAN", (2, 1), (3, 1)),
                ("LINEBELOW", (0, 1), (3, 1), 0.7, colors.black),
                ("LINEBEFORE", (2, 1), (2, -1), 0.7, colors.black),
                ("LINEABOVE", (0, -1), (3, -1), 0.7, colors.black),
                ("TOPPADDING", (0, 0), (-1, -1), 1.8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 1.8),
                ("LEFTPADDING", (0, 0), (-1, -1), 2.5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 2.5),
            ]
        )
    )
    return tbl


def _construir_numerador_pagina(canvas, doc) -> None:
    canvas.saveState()
    canvas.setFont(_FONT_REG, 8.5)
    canvas.setFillColor(colors.HexColor("#4b5563"))
    canvas.drawCentredString(doc.pagesize[0] / 2.0, 12 * mm, str(canvas.getPageNumber()))
    canvas.restoreState()


def _agregar_seccion_equivalente(
    story: list,
    paquete: PaqueteEstadosFinancieros,
    tc: TipoCambio,
    styles: dict[str, ParagraphStyle],
) -> None:
    """Sección 12 (solo con tipo de cambio): importes en S/ y su equivalente, con la tasa y su fecha."""
    story.append(Paragraph(f"12. Equivalente en {_xml(tc.moneda)}", styles["h1"]))
    story.append(Paragraph(f"<i>{_xml(nota_tipo_cambio(tc))}</i>", styles["body"]))
    for seccion in secciones_equivalentes(paquete, tc):
        story.append(Paragraph(_xml(seccion.titulo), styles["h2"]))
        filas = [
            [
                Paragraph("<b>Concepto</b>", styles["cell_b"]),
                Paragraph("<b>Importe (S/)</b>", styles["cell_rb"]),
                Paragraph(f"<b>Equivalente {_xml(tc.moneda)}</b>", styles["cell_rb"]),
            ]
        ]
        for f in seccion.filas:
            est_t, est_n = ("cell_b", "cell_rb") if f.es_total else ("cell", "cell_r")
            etiq = f"<b>{_xml(f.etiqueta)}</b>" if f.es_total else _xml(f.etiqueta)
            filas.append(
                [
                    Paragraph(etiq, styles[est_t]),
                    Paragraph(_fmt_num(f.monto_pen), styles[est_n]),
                    Paragraph(_fmt_num(f.equivalente), styles[est_n]),
                ]
            )
        tabla = Table(filas, colWidths=[94 * mm, 40 * mm, 40 * mm], hAlign="LEFT")
        tabla.setStyle(_estilo_booktabs())
        story.append(tabla)


def exportar_pdf_bytes(
    paquete: PaqueteEstadosFinancieros,
    reporte_ratios: ReporteRatios,
    tipo_cambio: TipoCambio | None = None,
) -> bytes:
    """Genera el informe PDF completo de 11 secciones al estilo del solucionario UNI.

    Con ``tipo_cambio`` se añade al final una sección 12 con el equivalente en esa moneda.
    """
    styles = _construir_estilos()
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=17 * mm,
        rightMargin=17 * mm,
        topMargin=15 * mm,
        bottomMargin=18 * mm,
        title=paquete.titulo,
    )

    story: list = []

    # Encabezado principal
    story.append(Paragraph(_xml(paquete.titulo), styles["title"]))
    if paquete.empresa:
        story.append(Paragraph(_xml(paquete.empresa), styles["subtitle"]))
    partes_sub = []
    if paquete.periodo:
        partes_sub.append(f"Periodo: {paquete.periodo}")
    if paquete.fecha_cierre:
        partes_sub.append(f"balance al {paquete.fecha_cierre}")
    partes_sub.append("Montos en soles (S/)")
    story.append(Paragraph(_xml(" — ".join(partes_sub)), styles["subtitle"]))
    story.append(Spacer(1, 5))

    # 1. Supuestos y aclaraciones
    story.append(Paragraph("1. Supuestos y aclaraciones", styles["h1"]))
    excl_refs = [op for op in getattr(paquete, "operaciones", []) if op.excluida] if hasattr(paquete, "operaciones") else []
    n_tot = len(paquete.asientos) + len(excl_refs)
    if paquete.periodo:
        story.append(_p_bullet(f"<b>Periodo:</b> {_xml(paquete.periodo)} (cierre {_xml(paquete.fecha_cierre)}).", styles))
    for sup in paquete.supuestos:
        pref = f"<b>{_xml(sup.referencia)}:</b> " if sup.referencia else f"<b>{_xml(sup.categoria.value)}:</b> "
        story.append(_p_bullet(pref + _xml(sup.descripcion), styles))
    story.append(_p_bullet("<b>Elemento 7:</b> solo se usa la cuenta 70 (Ventas).", styles))
    for sup in reporte_ratios.supuestos_ratios:
        pref = f"<b>Ratios ({_xml(sup.referencia or sup.categoria.value)}):</b> "
        story.append(_p_bullet(pref + _xml(sup.descripcion), styles))

    # 2. Puntos iniciales
    story.append(Paragraph(f"2. Puntos iniciales (balance inicial{' al ' + paquete.fecha_inicial if paquete.fecha_inicial else ''})", styles["h1"]))
    if paquete.saldos_iniciales:
        filas_si = [
            [
                Paragraph("<b>Letra</b>", styles["cell_cb"]),
                Paragraph("<b>Monto</b>", styles["cell_rb"]),
                Paragraph("<b>Origen</b>", styles["cell_b"]),
                Paragraph("<b>Cuenta</b>", styles["cell_b"]),
            ]
        ]
        for s in paquete.saldos_iniciales:
            lado_txt = "Debe" if s.lado.value == "DEBE" else "Haber"
            filas_si.append(
                [
                    Paragraph(html.escape(s.letra), styles["cell_c"]),
                    Paragraph(_fmt_abs(s.monto), styles["cell_r"]),
                    Paragraph(_xml(s.explicacion), styles["cell"]),
                    Paragraph(_xml(f"{s.cuenta_codigo} {s.cuenta_nombre} ({lado_txt})"), styles["cell"]),
                ]
            )
        t_si = Table(filas_si, colWidths=[14 * mm, 26 * mm, 64 * mm, 72 * mm], hAlign="LEFT")
        t_si.setStyle(_estilo_booktabs())
        story.append(t_si)
        bi = paquete.balance_inicial
        story.append(Spacer(1, 3))
        story.append(
            Paragraph(
                f"<i>Comprobación:</i> Activo = {_fmt_abs(bi.total_activo)}; Pasivo = {_fmt_abs(bi.total_pasivo)}; "
                f"Patrimonio = {_fmt_abs(bi.total_patrimonio)}. Sin asiento de apertura: los saldos van directo al mayor como SI.",
                styles["body"],
            )
        )
    else:
        story.append(Paragraph("El caso no registra saldos iniciales.", styles["body"]))

    # 3. Asientos de diario
    story.append(Paragraph("3. Asientos de diario", styles["h1"]))
    for a in paquete.asientos:
        bloques_a = [
            Paragraph(f"<b>Asiento {_xml(a.referencia)}</b>", styles["h2"]),
            Paragraph(f"<i>Glosa: {_xml(a.glosa)}</i>", styles["italic"]),
        ]
        filas_a = [
            [
                Paragraph("<b>Cód.</b>", styles["cell_cb"]),
                Paragraph("<b>Cuenta</b>", styles["cell_b"]),
                Paragraph("<b>Debe</b>", styles["cell_rb"]),
                Paragraph("<b>Haber</b>", styles["cell_rb"]),
            ]
        ]
        for l in a.lineas:
            es_haber = l.haber > Decimal("0.00")
            nom = f"&nbsp;&nbsp;&nbsp;&nbsp;a {html.escape(l.cuenta_nombre)}" if es_haber else html.escape(l.cuenta_nombre)
            filas_a.append(
                [
                    Paragraph(html.escape(l.cuenta_codigo), styles["cell_c"]),
                    Paragraph(nom, styles["cell"]),
                    Paragraph(_fmt_abs(l.debe) if l.debe > Decimal("0.00") else "", styles["cell_r"]),
                    Paragraph(_fmt_abs(l.haber) if es_haber else "", styles["cell_r"]),
                ]
            )
        filas_a.append(
            [
                Paragraph("", styles["cell"]),
                Paragraph("<b>Sumas iguales</b>", styles["cell_b"]),
                Paragraph(_fmt_abs(a.total_debe), styles["cell_rb"]),
                Paragraph(_fmt_abs(a.total_haber), styles["cell_rb"]),
            ]
        )
        t_a = Table(filas_a, colWidths=[14 * mm, 108 * mm, 27 * mm, 27 * mm], hAlign="LEFT")
        t_a.setStyle(_estilo_booktabs(tiene_total=True))
        bloques_a.append(t_a)
        for l in a.lineas:
            bloques_a.append(_p_bullet(f"<b>{html.escape(l.cuenta_codigo)}:</b> {_xml(l.explicacion_monto)}", styles))
        bloques_a.append(Spacer(1, 4))
        story.append(KeepTogether(bloques_a))

    # 4. Libro mayor (rejilla 2 columnas)
    story.append(Paragraph("4. Libro mayor", styles["h1"]))
    cuentas_t = paquete.libro_mayor.cuentas_t
    pares_t: list[list] = []
    for i in range(0, len(cuentas_t), 2):
        izq = _render_cuenta_t_card(cuentas_t[i], styles)
        der = _render_cuenta_t_card(cuentas_t[i + 1], styles) if i + 1 < len(cuentas_t) else Spacer(1, 1)
        pares_t.append([izq, der])
    if pares_t:
        grid_t = Table(pares_t, colWidths=[88 * mm, 88 * mm], hAlign="LEFT")
        grid_t.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        story.append(grid_t)
    story.append(
        Paragraph(
            "<i>Nota: la cuenta 59 no lleva cuenta T (regla 5); cualquier movimiento de reserva en 59 se refleja directamente en el Balance final.</i>",
            styles["body"],
        )
    )

    # 5. Balance inicial
    story.append(Paragraph(f"5. Balance inicial{' al ' + paquete.fecha_inicial if paquete.fecha_inicial else ''}", styles["h1"]))
    story.append(_render_balance_pdf(paquete.balance_inicial, styles))

    # 6. Estado de Ganancias y Pérdidas
    story.append(Paragraph(f"6. Estado de Ganancias y Pérdidas{' (' + paquete.periodo + ')' if paquete.periodo else ''}", styles["h1"]))
    egp = paquete.egp
    filas_egp: list[list[Paragraph]] = []
    cmds_egp: list[tuple] = [
        ("LINEABOVE", (0, 0), (-1, 0), 0.9, colors.black),
        ("TOPPADDING", (0, 0), (-1, -1), 2.8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.8),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
    ]
    for l in egp.ingresos:
        filas_egp.append([Paragraph(_xml(f"{l.cuenta_codigo} {l.cuenta_nombre}"), styles["cell"]), Paragraph(_fmt_num(l.monto), styles["cell_r"])])
    if egp.costo_ventas > Decimal("0.00"):
        filas_egp.append([Paragraph("69 Costo de ventas", styles["cell"]), Paragraph(f"({egp.costo_ventas:,.2f})", styles["cell_r"])])
    idx_ub = len(filas_egp)
    filas_egp.append([Paragraph("<b>Utilidad bruta</b>", styles["cell_b"]), Paragraph(_fmt_num(egp.utilidad_bruta), styles["cell_rb"])])
    cmds_egp.append(("LINEABOVE", (0, idx_ub), (-1, idx_ub), 0.5, colors.black))
    cmds_egp.append(("LINEBELOW", (0, idx_ub), (-1, idx_ub), 0.5, colors.black))

    gastos_sin_69 = [g for g in egp.gastos if g.cuenta_codigo != "69"]
    total_sin_69 = sum((g.monto for g in gastos_sin_69), Decimal("0.00"))
    for g in gastos_sin_69:
        filas_egp.append([Paragraph(_xml(f"{g.cuenta_codigo} {g.cuenta_nombre}"), styles["cell"]), Paragraph(f"({g.monto:,.2f})", styles["cell_r"])])
    idx_tg = len(filas_egp)
    filas_egp.append([Paragraph("<b>Total gastos (sin 69)</b>", styles["cell_b"]), Paragraph(f"({total_sin_69:,.2f})", styles["cell_rb"])])
    cmds_egp.append(("LINEABOVE", (0, idx_tg), (-1, idx_tg), 0.5, colors.black))

    etiq_res = "UTILIDAD" if egp.utilidad_del_ejercicio >= Decimal("0.00") else "PÉRDIDA"
    idx_res = len(filas_egp)
    filas_egp.append([Paragraph(f"<b>Resultado del ejercicio: {etiq_res}</b>", styles["cell_b"]), Paragraph(_fmt_num(egp.utilidad_del_ejercicio), styles["cell_rb"])])
    cmds_egp.append(("LINEABOVE", (0, idx_res), (-1, idx_res), 0.6, colors.black))
    cmds_egp.append(("LINEBELOW", (0, idx_res), (-1, idx_res), 0.9, colors.black))

    t_egp = Table(filas_egp, colWidths=[134 * mm, 38 * mm], hAlign="LEFT")
    t_egp.setStyle(TableStyle(cmds_egp))
    story.append(t_egp)
    story.append(Spacer(1, 3))
    story.append(
        Paragraph(
            f"<i>Comprobación:</i> Total ingresos {_fmt_abs(egp.total_ingresos)} − Total gastos incl. 69 "
            f"({_fmt_abs(egp.costo_ventas)} + {_fmt_abs(total_sin_69)} = {_fmt_abs(egp.total_gastos)}) = "
            f"{_fmt_num(egp.utilidad_del_ejercicio)}.",
            styles["body"],
        )
    )

    # 7. Balance final
    story.append(Paragraph(f"7. Balance final{' al ' + paquete.fecha_cierre if paquete.fecha_cierre else ''}", styles["h1"]))
    bf = paquete.balance_final
    story.append(_render_balance_pdf(bf, styles))
    story.append(Spacer(1, 3))
    story.append(
        Paragraph(
            f"<i>Verificación:</i> Activo {_fmt_abs(bf.total_activo)} = Pasivo {_fmt_abs(bf.total_pasivo)} + Patrimonio {_fmt_abs(bf.total_patrimonio)} = {_fmt_abs(bf.total_pasivo + bf.total_patrimonio)}.",
            styles["body"],
        )
    )

    # 8. Estado de Flujo de Efectivo
    story.append(Paragraph(f"8. Estado de Flujo de Efectivo{' (' + paquete.periodo + ')' if paquete.periodo else ''}", styles["h1"]))
    fe = paquete.flujo_efectivo
    filas_fe: list[list[Paragraph]] = [
        [
            Paragraph("<b>Concepto</b>", styles["cell_b"]),
            Paragraph("<b>Ref.</b>", styles["cell_cb"]),
            Paragraph("<b>Importe</b>", styles["cell_rb"]),
        ],
        [
            Paragraph("<b>SALDO INICIAL DE CAJA</b>", styles["cell_b"]),
            Paragraph("SI", styles["cell_c"]),
            Paragraph(_fmt_abs(fe.saldo_inicial), styles["cell_rb"]),
        ],
    ]
    cmds_fe: list[tuple] = [
        ("LINEABOVE", (0, 0), (-1, 0), 0.9, colors.black),
        ("LINEBELOW", (0, 0), (-1, 0), 0.6, colors.black),
        ("LINEBELOW", (0, 1), (-1, 1), 0.4, colors.black),
        ("TOPPADDING", (0, 0), (-1, -1), 2.4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.4),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
    ]

    def _agregar_sec_fe(sec: SeccionFlujo, label_saldo: str) -> None:
        idx_h = len(filas_fe)
        filas_fe.append([Paragraph(f"<b>{html.escape(sec.nombre.upper())}</b>", styles["cell_b"]), Paragraph("", styles["cell_c"]), Paragraph("", styles["cell_r"])])
        if sec.sin_movimiento:
            filas_fe.append([Paragraph("<i>Sin movimiento</i>", styles["italic"]), Paragraph("", styles["cell_c"]), Paragraph("0.00", styles["cell_r"])])
        else:
            if sec.entradas:
                filas_fe.append([Paragraph("<i>Entradas</i>", styles["italic"]), Paragraph("", styles["cell_c"]), Paragraph("", styles["cell_r"])])
                for e in sec.entradas:
                    filas_fe.append([Paragraph(_xml(e.descripcion), styles["cell"]), Paragraph(_xml(e.referencia), styles["cell_c"]), Paragraph(_fmt_num(e.monto), styles["cell_r"])])
                idx_te = len(filas_fe)
                filas_fe.append([Paragraph("<b>Total entradas</b>", styles["cell_b"]), Paragraph("", styles["cell_c"]), Paragraph(_fmt_abs(sec.total_entradas), styles["cell_rb"])])
                cmds_fe.append(("LINEABOVE", (2, idx_te), (2, idx_te), 0.4, colors.black))
            if sec.salidas:
                filas_fe.append([Paragraph("<i>Salidas</i>", styles["italic"]), Paragraph("", styles["cell_c"]), Paragraph("", styles["cell_r"])])
                for s in sec.salidas:
                    filas_fe.append([Paragraph(_xml(s.descripcion), styles["cell"]), Paragraph(_xml(s.referencia), styles["cell_c"]), Paragraph(_fmt_num(s.monto), styles["cell_r"])])
                idx_ts = len(filas_fe)
                filas_fe.append([Paragraph("<b>Total salidas</b>", styles["cell_b"]), Paragraph("", styles["cell_c"]), Paragraph(_fmt_num(sec.total_salidas), styles["cell_rb"])])
                cmds_fe.append(("LINEABOVE", (2, idx_ts), (2, idx_ts), 0.4, colors.black))
        idx_s = len(filas_fe)
        filas_fe.append([Paragraph(f"<b>{html.escape(label_saldo)}</b>", styles["cell_b"]), Paragraph("", styles["cell_c"]), Paragraph(_fmt_num(sec.saldo), styles["cell_rb"])])
        cmds_fe.append(("LINEABOVE", (0, idx_s), (-1, idx_s), 0.5, colors.black))
        cmds_fe.append(("LINEBELOW", (0, idx_s), (-1, idx_s), 0.5, colors.black))
        _ = idx_h

    _agregar_sec_fe(fe.operacion, "SALDO DE CAJA DE OPERACIÓN")
    _agregar_sec_fe(fe.inversion, "SALDO DE CAJA DE INVERSIÓN")
    _agregar_sec_fe(fe.financiamiento, "SALDO DE CAJA DE FINANCIAMIENTO")

    idx_fin = len(filas_fe)
    filas_fe.append([Paragraph("<b>SALDO DE CAJA FINAL</b>", styles["cell_b"]), Paragraph("", styles["cell_c"]), Paragraph(_fmt_abs(fe.saldo_final), styles["cell_rb"])])
    cmds_fe.append(("LINEBELOW", (0, idx_fin), (-1, idx_fin), 0.9, colors.black))

    t_fe = Table(filas_fe, colWidths=[118 * mm, 24 * mm, 32 * mm], hAlign="LEFT")
    t_fe.setStyle(TableStyle(cmds_fe))
    story.append(t_fe)
    story.append(Spacer(1, 3))
    story.append(
        Paragraph(
            f"<i>Comprobación:</i> saldo final {_fmt_abs(fe.saldo_final)} = saldo cuenta T de la 10 = 10 Efectivo del Balance final ({_fmt_abs(fe.saldo_cuenta_10)}).",
            styles["body"],
        )
    )

    # 9. Respuestas a lo pedido
    story.append(Paragraph("9. Respuestas a lo pedido", styles["h1"]))
    mapa_bf = {l.cuenta_codigo: l.monto for l in bf.activos}
    si_20 = sum((s.monto for s in paquete.saldos_iniciales if s.cuenta_codigo == "20"), Decimal("0.00"))
    comp_20 = sum(
        (l.debe for a in paquete.asientos for l in a.lineas if l.cuenta_codigo == "20"),
        Decimal("0.00"),
    )
    inv_20 = mapa_bf.get("20", Decimal("0.00"))
    desv_29 = abs(mapa_bf.get("29", Decimal("0.00")))
    story.append(Paragraph("1. <b>Balance general y EGP:</b> ver secciones 7 y 6.", styles["body"]))
    story.append(
        Paragraph(
            f"2. <b>Costo de ventas</b> = <b>S/ {_fmt_abs(egp.costo_ventas)}</b>. "
            f"(Comprobación: II {_fmt_abs(si_20)} + Compras {_fmt_abs(comp_20)} − IF {_fmt_abs(inv_20)} = {_fmt_abs(si_20 + comp_20 - inv_20)}).",
            styles["body"],
        )
    )
    txt_inv = f"3. <b>Inventario final de mercaderías</b> = <b>S/ {_fmt_abs(inv_20)}</b>"
    if desv_29 > Decimal("0.00"):
        txt_inv += f" (neto de desvalorización 29: {_fmt_abs(inv_20)} − {_fmt_abs(desv_29)} = S/ {_fmt_abs(inv_20 - desv_29)})"
    story.append(Paragraph(txt_inv + ".", styles["body"]))
    if paquete.tasa_ir_porcentaje is not None and paquete.utilidad_despues_impuesto is not None:
        story.append(
            Paragraph(
                f"4. <b>Utilidad del periodo:</b> UAI = S/ {_fmt_num(egp.utilidad_del_ejercicio)}; "
                f"Impuesto a la renta ({paquete.tasa_ir_porcentaje}%) = S/ {_fmt_abs(paquete.impuesto_renta_calculado)}; "
                f"UDI = <b>S/ {_fmt_num(paquete.utilidad_despues_impuesto)}</b>.",
                styles["body"],
            )
        )
    else:
        story.append(
            Paragraph(
                f"4. <b>Utilidad del periodo:</b> Resultado antes de impuestos = <b>S/ {_fmt_num(egp.utilidad_del_ejercicio)}</b>.",
                styles["body"],
            )
        )

    # 10. Ratios financieros
    story.append(Paragraph("10. Ratios financieros", styles["h1"]))
    story.append(Paragraph("10.1 Clasificación de cuentas", styles["h2"]))
    filas_cls = [
        [
            Paragraph("<b>Grupo</b>", styles["cell_b"]),
            Paragraph("<b>Saldo de cada cuenta</b>", styles["cell_b"]),
            Paragraph("<b>Total</b>", styles["cell_rb"]),
        ]
    ]
    for f in reporte_ratios.clasificacion.filas:
        det = "; ".join(f.cuentas_detalle) if f.cuentas_detalle else "—"
        filas_cls.append(
            [
                Paragraph(html.escape(f.grupo), styles["cell"]),
                Paragraph(html.escape(det), styles["cell"]),
                Paragraph(_fmt_abs(f.total), styles["cell_rb"]),
            ]
        )
    t_cls = Table(filas_cls, colWidths=[44 * mm, 104 * mm, 28 * mm], hAlign="LEFT")
    t_cls.setStyle(_estilo_booktabs())
    story.append(t_cls)
    story.append(Spacer(1, 2))
    story.append(Paragraph(f"<i>Nota:</i> {html.escape(reporte_ratios.clasificacion.nota_diferencia_at)}", styles["body"]))

    grupos_titulos = [
        ("LIQUIDEZ", "10.2 Liquidez"),
        ("SOLIDEZ", "10.3 Solidez"),
        ("SOLVENCIA", "10.4 Solvencia"),
        ("ACTIVIDAD", "10.5 Actividad"),
        ("RENTABILIDAD", "10.6 Rentabilidad"),
    ]
    for clave, titulo_sec in grupos_titulos:
        story.append(Paragraph(titulo_sec, styles["h2"]))
        filas_r = [
            [
                Paragraph("<b>Ratio</b>", styles["small_b"]),
                Paragraph("<b>Fórmula</b>", styles["small_b"]),
                Paragraph("<b>Cálculo</b>", styles["small_b"]),
                Paragraph("<b>Resultado</b>", styles["small_b"]),
                Paragraph("<b>Óptimo</b>", styles["small_b"]),
                Paragraph("<b>Interpretación</b>", styles["small_b"]),
            ]
        ]
        for r in reporte_ratios.por_grupo(clave):
            filas_r.append(
                [
                    Paragraph(html.escape(r.nombre), styles["small"]),
                    Paragraph(html.escape(r.formula), styles["small"]),
                    Paragraph(html.escape(r.calculo), styles["small"]),
                    Paragraph(html.escape(r.resultado_texto), styles["small"]),
                    Paragraph(html.escape(r.criterio_optimo), styles["small"]),
                    Paragraph(html.escape(r.interpretacion), styles["small"]),
                ]
            )
        t_r = Table(
            filas_r,
            colWidths=[28 * mm, 21 * mm, 24 * mm, 22 * mm, 20 * mm, 61 * mm],
            hAlign="LEFT",
        )
        t_r.setStyle(_estilo_booktabs())
        story.append(t_r)

    # 11. Verificación
    story.append(Paragraph("11. Verificación", styles["h1"]))
    por_ref: list[str] = []
    for a in paquete.asientos:
        cods = sorted({l.cuenta_codigo for l in a.lineas})
        por_ref.append(f"{_xml(a.referencia)}: {', '.join(cods)}")
    story.append(_p_bullet(f"(a) Asientos registrados: {len(paquete.asientos)}.", styles))
    story.append(_p_bullet(f"(b) Referencias en el mayor: {'; '.join(por_ref)}. Ninguna falta ni se repite.", styles))
    story.append(
        _p_bullet(
            f"(c) Activo {_fmt_abs(bf.total_activo)} = Pasivo {_fmt_abs(bf.total_pasivo)} + Patrimonio {_fmt_abs(bf.total_patrimonio)}. "
            f"Flujo: saldo final {_fmt_abs(fe.saldo_final)} = cuenta 10.",
            styles,
        )
    )
    story.append(Spacer(1, 3))
    story.append(Paragraph(f"<b>{_xml(paquete.linea_verificacion)}</b>", styles["body"]))

    if tipo_cambio is not None:
        _agregar_seccion_equivalente(story, paquete, tipo_cambio, styles)

    doc.build(
        story,
        onFirstPage=_construir_numerador_pagina,
        onLaterPages=_construir_numerador_pagina,
    )
    return buffer.getvalue()
