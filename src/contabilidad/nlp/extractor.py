"""Extractor determinista de montos, porcentajes, IGV, crédito/efectivo y conceptos."""

from __future__ import annotations

import re
import unicodedata
from decimal import Decimal
from enum import Enum

from pydantic import BaseModel, Field

from contabilidad.domain.exceptions import ReglaContableError


class ModalidadPago(str, Enum):
    """Forma de cobro/pago detectada en el texto de la operación."""

    EFECTIVO_EXPLICITO = "EFECTIVO_EXPLICITO"
    CREDITO_EXPLICITO = "CREDITO_EXPLICITO"
    PARCIAL = "PARCIAL"
    NO_ESPECIFICADO = "NO_ESPECIFICADO"


class ModoIGV(str, Enum):
    """Tratamiento tributario del IGV indicado en la operación."""

    ANADIR = "ANADIR"
    INCLUIDO = "INCLUIDO"
    SIN_IGV = "SIN_IGV"
    NO_ESPECIFICADO = "NO_ESPECIFICADO"


class DatosExtraidos(BaseModel):
    """Entidades estructuradas extraídas de una operación contable."""

    texto_original: str
    texto_normalizado: str
    montos: list[Decimal] = Field(default_factory=list)
    monto_principal: Decimal | None = None
    costo_ventas: Decimal | None = None
    porcentaje_costo_ventas: Decimal | None = None
    porcentaje_margen: Decimal | None = None
    porcentaje_cts: Decimal | None = None
    cantidad_unidades: Decimal | None = None
    precio_unitario: Decimal | None = None
    es_tasa_anual: bool = False
    intereses: Decimal | None = None
    existencias_finales: Decimal | None = None
    porcentajes: list[Decimal] = Field(default_factory=list)
    porcentaje_efectivo: Decimal | None = None
    porcentaje_saldo: Decimal | None = None
    modalidad_pago: ModalidadPago = ModalidadPago.NO_ESPECIFICADO
    modo_igv: ModoIGV = ModoIGV.NO_ESPECIFICADO
    sujetos: list[str] = Field(default_factory=list)
    conceptos: list[str] = Field(default_factory=list)


_NUM_PAT = r"\d{1,3}(?: \d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)*"
_PATRON_PORCENTAJE = re.compile(r"(\d+(?:[.,]\d+)?)\s*%")
_PATRON_NUMERO = re.compile(rf"(?:s/\.?\s*)?({_NUM_PAT})")

# Fracciones en texto español y fracciones numéricas (a/b) -> porcentaje (0-100)
_FRACCIONES_TEXTO: tuple[tuple[str, Decimal], ...] = (
    (r"(?:las\s+)?cuatro\s+quintas\s+partes|cuatro\s+quintos", Decimal("80")),
    (r"(?:las\s+)?tres\s+cuartas\s+partes|tres\s+cuartos", Decimal("75")),
    (r"(?:las\s+)?dos\s+terceras\s+partes|dos\s+tercios", Decimal("66.6667")),
    (r"(?:las\s+)?tres\s+quintas\s+partes|tres\s+quintos", Decimal("60")),
    (r"(?:las\s+)?dos\s+quintas\s+partes|dos\s+quintos", Decimal("40")),
    (r"(?:las\s+)?cinco\s+sextas\s+partes|cinco\s+sextos", Decimal("83.3333")),
    (r"(?:las\s+)?siete\s+octavas\s+partes|siete\s+octavos", Decimal("87.5")),
    (r"(?:las\s+)?cinco\s+octavas\s+partes|cinco\s+octavos", Decimal("62.5")),
    (r"(?:las\s+)?tres\s+octavas\s+partes|tres\s+octavos", Decimal("37.5")),
    (r"(?:la\s+)?mitad|un\s+medio", Decimal("50")),
    (r"(?:la\s+)?tercera\s+parte|un\s+tercio", Decimal("33.3333")),
    (r"(?:la\s+)?cuarta\s+parte|un\s+cuarto", Decimal("25")),
    (r"(?:la\s+)?quinta\s+parte|un\s+quinto", Decimal("20")),
    (r"(?:la\s+)?sexta\s+parte|un\s+sexto", Decimal("16.6667")),
    (r"(?:la\s+)?octava\s+parte|un\s+octavo", Decimal("12.5")),
    (r"(?:la\s+)?decima\s+parte|un\s+decimo", Decimal("10")),
)
_PATRON_FRACCION_NUM = re.compile(r"(?<![/\d])([1-9])\s*/\s*([2-9]|10)(?![/\d])")
_FRACCION_ALTERNATIVAS = "|".join(p for p, _ in _FRACCIONES_TEXTO)
_PATRON_FRACCION_CUALQUIERA = re.compile(
    rf"\b(?:{_FRACCION_ALTERNATIVAS})\b|(?<![/\d])[1-9]\s*/\s*(?:[2-9]|10)(?![/\d])"
)


def _fraccion_a_porcentaje(fragmento: str) -> Decimal | None:
    """Convierte una fracción textual o numérica (ej. 'cuarta parte', '3/4') a porcentaje (0-100)."""
    frag = fragmento.strip()
    m_num = _PATRON_FRACCION_NUM.fullmatch(frag)
    if m_num:
        num = Decimal(m_num.group(1))
        den = Decimal(m_num.group(2))
        if Decimal("0") < num < den:
            return (num * Decimal("100") / den).quantize(Decimal("0.0001"))
        return None
    for pat, pct in _FRACCIONES_TEXTO:
        if re.fullmatch(pat, frag):
            return pct
    return None


def _buscar_fraccion_en_texto(texto: str) -> tuple[Decimal, int, int] | None:
    """Busca la primera fracción textual o numérica en un texto y devuelve (porcentaje, inicio, fin)."""
    m = _PATRON_FRACCION_CUALQUIERA.search(texto)
    if not m:
        return None
    pct = _fraccion_a_porcentaje(m.group(0))
    if pct is None:
        return None
    return pct, m.start(), m.end()

_PATRON_IGV_ANADIR = re.compile(
    r"(?:\+\s*(?:el\s+)?igv\b"
    r"|\b(?:anadir|agregar|mas|adicionar)(?:\s+por\s+concepto\s+de)?\s+(?:el\s+)?igv\b"
    r"|\bincluir\s+adicional\s+(?:el\s+)?igv\b"
    r"|\bfalta\s+(?:anadir|incluir|considerar)\s+(?:el\s+)?igv\b"
    r"|\bno\s+incluye[n]?\s+(?:el\s+)?igv\b)"
)
_PATRON_IGV_INCLUIDO = re.compile(
    r"(?:\b(?:incluido|incluye|inc\.?)\s+(?:el\s+)?igv\b|\bigv\s+incluido\b|\bcon\s+igv\s+incluido\b)"
)
_PATRON_IGV_SIN = re.compile(
    r"\b(?:sin\s+igv|exonerad[oa]|inafect[oa]|no\s+afect[oa])\b"
)

_PATRON_CV_PCT = re.compile(
    r"(?:costo\s+de\s+(?:ventas?|la\s+mercaderia|mercaderias)|cuyo\s+costo(?:\s+de\s+ventas?)?|su\s+costo(?:\s+de\s+ventas?)?)[^0-9%]{0,30}(\d+(?:[.,]\d+)?)\s*%"
)
_PATRON_CV_MONTO = re.compile(
    rf"(?:costo\s+de\s+(?:ventas?|la\s+mercaderia|mercaderias)|(?:cuyo|su|el)\s+costo(?:\s+(?:de\s+ventas?|es|fue))?(?:\s+de)?)[^0-9%]{{0,25}}(?:s/\.?\s*)?({_NUM_PAT})\b(?!\s*%)"
)
_PATRON_MARGEN = re.compile(r"\bganando\s+(?:el\s+)?(\d+(?:[.,]\d+)?)\s*%")
_PATRON_CTS = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*%\s*(?:adicional\s+)?(?:para\s+|por\s+)?(?:compensacion\s+de\s+tiempo\s+de\s+servicios|cts)\b"
)
_PATRON_ACCIONES = re.compile(
    r"(\d{1,3}(?:[., ]\d{3})+|\d+)\s+acciones\b[^0-9]{0,25}?(?:s/\.?\s*)?(\d+(?:[.,]\d+)?)"
)
_PATRON_INTERESES_ANTES = re.compile(
    rf"(?:interes(?:es)?(?:\s+(?:de|por))?)[^0-9%]{{0,50}}(?:s/\.?\s*)?({_NUM_PAT})\b(?!\s*%)"
)
_PATRON_INTERESES_DESPUES = re.compile(
    rf"(?:s/\.?\s*)?({_NUM_PAT})\s+de\s+interes(?:es)?\b"
)
_PATRON_EF_MONTO = re.compile(
    rf"(?:existencias?\s+final(?:es)?|inventario\s+final)[^0-9%]{{0,30}}(?:s/\.?\s*)?({_NUM_PAT})\b(?!\s*%)"
)
_PATRON_PCT_SALDO = re.compile(
    r"(?:cobr\w+|pag\w+|cancel\w+|recuper\w+)\s+(?:el\s+)?(\d+(?:[.,]\d+)?)\s*%\s+de\s+(?:las?\s+)?(?:cuentas?|facturas?|letras?)\s+por\s+(?:cobrar|pagar)"
)

_PATRON_PCT_EFECTIVO = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*%\s*(?:en\s+efectivo|al\s+contado|con\s+cheque|por\s+transferencia|mediante\s+transferencia|por\s+caja|por\s+banco)"
)
_PATRON_PCT_CANCELA = re.compile(
    r"(?:se\s+(?:cancela|paga|cobra)|cancela(?:ndo)?)\s+(?:solo\s+)?(?:el\s+)?(\d+(?:[.,]\d+)?)\s*%"
)
_PATRON_PCT_CREDITO = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*%\s*(?:al\s+credito|a\s+plazo|a\s+credito|queda\s+pendiente)"
)

_PATRON_CREDITO = re.compile(
    r"\b(?:al\s+credito|a\s+credito|a\s+plazo|queda\s+pendiente|pendiente\s+de\s+(?:pago|cobro)|falta\s+(?:cobrar|pagar)|se\s+devenga|a\s+\d+\s+dias)\b"
)
_PATRON_EFECTIVO = re.compile(
    r"\b(?:en\s+efectivo|al\s+contado|mediante\s+transferencia|con\s+cheque|por\s+caja|por\s+banco|con\s+deposito)\b"
)

_SUJETOS_MAP: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("clientes", ("cliente", "clientes")),
    ("proveedores", ("proveedor", "proveedores")),
    ("banco", ("banco", "bancario", "bancaria", "entidad financiera")),
    ("personal", ("personal", "trabajador", "trabajadores", "empleado", "empleados", "planilla")),
    ("accionistas", ("accionista", "accionistas", "socio", "socios", "director", "directores")),
    ("sunat", ("sunat", "fisco", "administracion tributaria")),
    ("municipalidad", ("municipalidad", "municipio", "arbitrio", "arbitrios", "predial")),
    ("relacionadas", ("relacionada", "relacionadas", "vinculada", "vinculadas")),
    ("terceros", ("tercero", "terceros")),
)

_CONCEPTOS_MAP: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("mercaderias", ("mercaderia", "mercaderias")),
    ("materias_primas", ("materia prima", "materias primas", "insumo", "insumos")),
    ("suministros", ("suministro", "suministros", "utiles", "repuesto", "repuestos")),
    ("inversiones", ("acciones", "bolsa de valores", "bonos", "valores negociables")),
    (
        "activo_fijo",
        (
            "maquinaria",
            "maquina",
            "maquinas",
            "vehiculo",
            "camioneta",
            "muebles",
            "mueble",
            "mobiliario",
            "equipos",
            "equipo",
            "computadora",
            "computadoras",
            "terreno",
            "edificio",
            "inmueble",
            "inmuebles",
            "activo fijo",
        ),
    ),
    ("intangible", ("software", "intangible", "intangibles", "patente", "marca")),
    (
        "servicios",
        (
            "servicio",
            "servicios",
            "publicidad",
            "anuncio",
            "periodico",
            "luz",
            "agua",
            "cable",
            "telefono",
            "internet",
            "honorario",
            "honorarios",
            "flete",
            "mantenimiento",
            "asesoria",
            "transporte",
            "alquiler",
            "viaje",
            "viaticos",
        ),
    ),
    (
        "planilla",
        ("planilla", "planillas", "sueldo", "sueldos", "salario", "salarios", "remuneracion", "remuneraciones", "gratificacion", "cts", "empleados", "empleado", "quincena"),
    ),
    (
        "prestamo",
        (
            "prestamo",
            "prestamos",
            "pagare",
            "obligacion financiera",
            "cuota",
            "credito bancario",
            "deuda contraida",
            "documento por pagar",
            "intereses por prestamos",
        ),
    ),
    ("depreciacion", ("depreciacion", "amortizacion", "desvalorizacion", "cobranza dudosa")),
    ("tributos", ("arbitrio", "arbitrios", "predial", "tributo", "tributos", "licencia municipal", "impuesto del mes")),
    ("igv_pago", ("igv", "impuesto general a las ventas", "impuesto a la renta", "tributos adeudados", "impuestos por pagar")),
    ("anticipado", ("por adelantado", "adelantado", "anticipado", "anticipada", "seguro", "poliza")),
    ("activo_diferido", ("activos diferidos", "activo diferido")),
    ("reserva", ("reserva", "reservas", "utilidades de ejercicios anteriores", "utilidades acumuladas")),
    ("donacion_otros", ("donacion", "donaciones", "hermandad", "papeleria", "multa", "sancion")),
    ("capital", ("aporte", "aportan", "capital social", "aumento de capital")),
    (
        "otro_ingreso",
        ("alquileres ganados", "otros ingresos", "comisiones ganadas", "intereses ganados", "ingreso diverso"),
    ),
    ("consumo_inventario", ("consumo", "existencias finales", "inventario final")),
)


def normalizar_texto(texto: str) -> str:
    """Convierte texto a minúsculas sin tildes ni espacios redundantes."""
    descompuesto = unicodedata.normalize("NFD", texto)
    sin_tildes = "".join(c for c in descompuesto if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", sin_tildes.lower()).strip()


def parsear_numero_monetario(raw: str) -> Decimal:
    """Parsea montos en formato estándar (12,500.50), europeo (12.500,50), peruano (10.000) o con espacios (10 000)."""
    limpio = re.sub(r"[sS]/\.?|\s+", "", raw).strip()
    if not limpio:
        raise ReglaContableError(f"Número monetario vacío: {raw!r}")

    if "," in limpio and "." in limpio:
        if limpio.rfind(",") > limpio.rfind("."):
            limpio = limpio.replace(".", "").replace(",", ".")
        else:
            limpio = limpio.replace(",", "")
    elif "," in limpio:
        if re.fullmatch(r"\d{1,3}(?:,\d{3})+", limpio):
            limpio = limpio.replace(",", "")
        else:
            limpio = limpio.replace(",", ".")
    elif "." in limpio:
        if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", limpio):
            limpio = limpio.replace(".", "")

    return Decimal(limpio)


def _detectar_modo_igv(norm: str) -> ModoIGV:
    """Identifica si la operación añade IGV, lo incluye o no está afecta."""
    if _PATRON_IGV_SIN.search(norm):
        return ModoIGV.SIN_IGV
    if re.search(r"\bno\s+incluye[n]?\s+(?:el\s+)?igv\b", norm):
        return ModoIGV.ANADIR
    if _PATRON_IGV_INCLUIDO.search(norm):
        return ModoIGV.INCLUIDO
    if _PATRON_IGV_ANADIR.search(norm):
        return ModoIGV.ANADIR
    return ModoIGV.NO_ESPECIFICADO


def _es_numero_no_monetario(norm: str, inicio: int, fin: int) -> bool:
    """Filtra numeración inicial, porcentajes, plazos, códigos, fechas, años y números de cuenta."""
    despues = norm[fin : fin + 22]
    antes = norm[max(0, inicio - 28) : inicio]

    # Número de ítem al inicio de la operación: "1. ...", "2) ...", "(3) ..."
    if not antes.strip(" ([") and re.match(r"^\s*[.)\-:]\s+", despues):
        return True
    if re.match(r"^[a-z]", despues) or re.search(r"[a-z]$", antes):
        return True
    # Fracciones numéricas (1/4, 3/4) y fechas (31/12/2026)
    if re.match(r"^\s*/\s*\d", despues) or re.search(r"\d\s*/\s*$", antes):
        return True
    if re.match(r"^\s*%", despues):
        return True
    if re.match(r"^\s*(?:dias?|mes(?:es)?|anos?|cuotas?|unidades?|acciones?)\b", despues):
        return True
    if re.search(r"\b(?:cuenta|cta\.?|pcge|cuota\s+n|operacion|op\.?|cheque\s+n[°ºo]?\.?|n[°ºo]\.?|nro\.?)\s*$", antes):
        return True
    if re.search(
        r"(?:\bano|\benero|\bfebrero|\bmarzo|\babril|\bmayo|\bjunio|\bjulio|\bagosto|\bseptiembre|\bsetiembre|\boctubre|\bnoviembre|\bdiciembre)(?:\s+de(?:l)?)?\s+$",
        antes,
    ):
        return True
    if re.search(r"\b(?:el\s+dia|dia|a\s+partir\s+del)\s+$", antes):
        return True
    return False


def _extraer_montos(norm: str) -> list[Decimal]:
    """Extrae todos los montos monetarios relevantes del texto."""
    montos: list[Decimal] = []
    for match in _PATRON_NUMERO.finditer(norm):
        if _es_numero_no_monetario(norm, match.start(), match.end()):
            continue
        valor = parsear_numero_monetario(match.group(1))
        if valor > Decimal("0"):
            montos.append(valor)
    return montos


def _detectar_modalidad_y_porcentajes(
    norm: str,
    porcentaje_saldo: Decimal | None,
) -> tuple[ModalidadPago, Decimal | None]:
    """Determina la modalidad de pago (efectivo/crédito/parcial/no especificado)."""
    match_ef = _PATRON_PCT_EFECTIVO.search(norm) or _PATRON_PCT_CANCELA.search(norm)
    match_cred = _PATRON_PCT_CREDITO.search(norm)

    if match_ef:
        pct = Decimal(match_ef.group(1).replace(",", "."))
        if Decimal("0") < pct < Decimal("100"):
            return ModalidadPago.PARCIAL, pct
    if match_cred:
        pct_cred = Decimal(match_cred.group(1).replace(",", "."))
        if Decimal("0") < pct_cred < Decimal("100"):
            return ModalidadPago.PARCIAL, Decimal("100") - pct_cred

    # Fracciones en texto o numéricas asociadas a pago/cobro (ej. "cuarta parte al contado", "un tercio al crédito")
    clausulas_pago = re.split(r"[,;.]|\by\b", norm)
    for clausula in clausulas_pago:
        frac = _buscar_fraccion_en_texto(clausula)
        if frac is None:
            continue
        pct_frac, _, _ = frac
        if not (Decimal("0") < pct_frac < Decimal("100")):
            continue
        # Ignorar si la fracción pertenece al costo de ventas o a saldo de CxC/CxP
        if re.search(r"\bcosto\b|\bcuentas?\s+por\s+(?:cobrar|pagar)|\bfacturas?\s+por\s+(?:cobrar|pagar)", clausula):
            continue
        tiene_ef = bool(
            _PATRON_EFECTIVO.search(clausula)
            or re.search(r"\b(?:se\s+(?:cancela|paga|cobra)|cancela(?:ndo)?)\b", clausula)
        )
        tiene_cred = bool(_PATRON_CREDITO.search(clausula))
        if tiene_ef and not tiene_cred:
            return ModalidadPago.PARCIAL, pct_frac
        if tiene_cred and not tiene_ef:
            return ModalidadPago.PARCIAL, Decimal("100") - pct_frac

    if porcentaje_saldo is None:
        frac_global = _buscar_fraccion_en_texto(norm)
        if frac_global is not None:
            pct_g, ini_g, fin_g = frac_global
            contexto_g = norm[max(0, ini_g - 35) : min(len(norm), fin_g + 35)]
            if not re.search(r"\bcosto\b|\bcuentas?\s+por\s+(?:cobrar|pagar)", contexto_g) and (
                "efectivo" in norm or "contado" in norm or "credito" in norm or "plazo" in norm
            ):
                if _PATRON_CREDITO.search(norm[fin_g : fin_g + 28]) and not _PATRON_EFECTIVO.search(
                    norm[fin_g : fin_g + 28]
                ):
                    return ModalidadPago.PARCIAL, Decimal("100") - pct_g
                return ModalidadPago.PARCIAL, pct_g

    if porcentaje_saldo is None:
        if _PATRON_CREDITO.search(norm):
            return ModalidadPago.CREDITO_EXPLICITO, None
        # "por pagar"/"por cobrar" fuera de "cuentas por pagar/cobrar"
        if re.search(r"\b(?:por\s+pagar|por\s+cobrar)\b", norm) and not re.search(
            r"\b(?:cuentas|facturas|letras)\s+por\s+(?:cobrar|pagar)\b", norm
        ):
            return ModalidadPago.CREDITO_EXPLICITO, None

    if _PATRON_EFECTIVO.search(norm):
        return ModalidadPago.EFECTIVO_EXPLICITO, None

    return ModalidadPago.NO_ESPECIFICADO, None


def _detectar_etiquetas(
    norm: str,
    mapa: tuple[tuple[str, tuple[str, ...]], ...],
) -> list[str]:
    """Detecta etiquetas por presencia de palabras clave sin duplicados."""
    encontradas: list[str] = []
    for etiqueta, terminos in mapa:
        for termino in terminos:
            if re.search(rf"\b{re.escape(termino)}\b", norm):
                encontradas.append(etiqueta)
                break
    return encontradas


def extraer_datos(texto: str) -> DatosExtraidos:
    """Extrae de forma determinista montos, porcentajes, IGV, pago, sujetos y conceptos."""
    norm = normalizar_texto(texto)
    porcentajes = [
        Decimal(m.group(1).replace(",", ".")) for m in _PATRON_PORCENTAJE.finditer(norm)
    ]
    montos = _extraer_montos(norm)

    cv_pct_match = _PATRON_CV_PCT.search(norm)
    porcentaje_cv = (
        Decimal(cv_pct_match.group(1).replace(",", ".")) if cv_pct_match else None
    )
    if porcentaje_cv is None:
        cv_ctx = re.search(
            r"(?:costo\s+de\s+(?:ventas?|la\s+mercaderia|mercaderias)|(?:cuyo|su)\s+costo(?:\s+de\s+ventas?)?)([^.;]{0,45})",
            norm,
        )
        if cv_ctx:
            frac_cv = _buscar_fraccion_en_texto(cv_ctx.group(1))
            if frac_cv is not None:
                porcentaje_cv = frac_cv[0]

    margen_match = _PATRON_MARGEN.search(norm)
    porcentaje_margen = (
        Decimal(margen_match.group(1).replace(",", ".")) if margen_match else None
    )

    cts_match = _PATRON_CTS.search(norm)
    porcentaje_cts = (
        Decimal(cts_match.group(1).replace(",", ".")) if cts_match else None
    )

    acc_match = _PATRON_ACCIONES.search(norm)
    cantidad_unidades = (
        parsear_numero_monetario(acc_match.group(1)) if acc_match else None
    )
    precio_unitario = (
        parsear_numero_monetario(acc_match.group(2)) if acc_match else None
    )

    cv_monto_match = _PATRON_CV_MONTO.search(norm)
    costo_ventas = None
    if cv_monto_match and "anuncio" not in norm and "viaje" not in norm:
        costo_ventas = parsear_numero_monetario(cv_monto_match.group(1))

    int_match = _PATRON_INTERESES_ANTES.search(norm) or _PATRON_INTERESES_DESPUES.search(norm)
    intereses = parsear_numero_monetario(int_match.group(1)) if int_match else None

    ef_match = _PATRON_EF_MONTO.search(norm)
    existencias_finales = parsear_numero_monetario(ef_match.group(1)) if ef_match else None

    pct_saldo_match = _PATRON_PCT_SALDO.search(norm)
    porcentaje_saldo = (
        Decimal(pct_saldo_match.group(1).replace(",", ".")) if pct_saldo_match else None
    )
    if porcentaje_saldo is None:
        saldo_ctx = re.search(
            r"(?:cobr\w+|pag\w+|cancel\w+|recuper\w+)([^.;]{0,45})\s+de\s+(?:las?\s+)?(?:cuentas?|facturas?|letras?)\s+por\s+(?:cobrar|pagar)",
            norm,
        )
        if saldo_ctx:
            frac_saldo = _buscar_fraccion_en_texto(saldo_ctx.group(1))
            if frac_saldo is not None:
                porcentaje_saldo = frac_saldo[0]

    modalidad, pct_efectivo = _detectar_modalidad_y_porcentajes(norm, porcentaje_saldo)
    modo_igv = _detectar_modo_igv(norm)
    es_tasa_anual = bool(re.search(r"\banual\b", norm))

    # El monto principal prioriza el primer monto que no sea un componente secundario
    secundarios: list[Decimal] = [
        v for v in (costo_ventas, intereses, existencias_finales) if v is not None
    ]
    monto_principal: Decimal | None = None
    restantes = list(montos)
    for sec in secundarios:
        if sec in restantes:
            restantes.remove(sec)
    if restantes:
        monto_principal = restantes[0]
    elif montos:
        monto_principal = montos[0]

    return DatosExtraidos(
        texto_original=texto,
        texto_normalizado=norm,
        montos=montos,
        monto_principal=monto_principal,
        costo_ventas=costo_ventas,
        porcentaje_costo_ventas=porcentaje_cv,
        porcentaje_margen=porcentaje_margen,
        porcentaje_cts=porcentaje_cts,
        cantidad_unidades=cantidad_unidades,
        precio_unitario=precio_unitario,
        es_tasa_anual=es_tasa_anual,
        intereses=intereses,
        existencias_finales=existencias_finales,
        porcentajes=porcentajes,
        porcentaje_efectivo=pct_efectivo,
        porcentaje_saldo=porcentaje_saldo,
        modalidad_pago=modalidad,
        modo_igv=modo_igv,
        sujetos=_detectar_etiquetas(norm, _SUJETOS_MAP),
        conceptos=_detectar_etiquetas(norm, _CONCEPTOS_MAP),
    )
