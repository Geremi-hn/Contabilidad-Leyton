"""Capa 3: Memoria prioritaria de correcciones del usuario y plantillas parametrizadas."""

from __future__ import annotations

import re
from decimal import Decimal, ROUND_HALF_UP

from pydantic import BaseModel, Field
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from contabilidad.config import UMBRAL_SIMILITUD_MEMORIA
from contabilidad.db.repositories import AprendizajeRepository, EjemploAprendizajeDB
from contabilidad.domain.models import ActividadFlujo, Asiento, LineaAsiento
from contabilidad.domain.pcge import LadoContable, obtener_catalogo
from contabilidad.engine.accounting import (
    calcular_igv,
    desglosar_con_igv,
    redondear_moneda,
)
from contabilidad.nlp.extractor import DatosExtraidos, ModoIGV, extraer_datos, normalizar_texto
from contabilidad.nlp.rules import TipoOperacion

_STOPWORDS = frozenset(
    {
        "con",
        "del",
        "las",
        "los",
        "para",
        "por",
        "que",
        "una",
        "uno",
        "unos",
        "unas",
        "como",
        "sobre",
        "entre",
        "mas",
        "sin",
        "monto",
        "pct",
        "soles",
    }
)


class PlantillaLinea(BaseModel):
    """Representación parametrizada de una línea de asiento aprendida."""

    cuenta_codigo: str
    lado: LadoContable
    rol_monto: str  # BASE | IGV | TOTAL | COSTO_VENTAS | INTERESES | PROPORCION
    factor: str = "1.0000"
    es_igv: bool = False
    actividad_flujo: ActividadFlujo = ActividadFlujo.NO_APLICA
    explicacion_base: str


class PlantillaAsiento(BaseModel):
    """Estructura reutilizable aprendida tras la confirmación/edición humana."""

    tipo_operacion: str
    usa_igv: bool = False
    glosa_base: str
    lineas: list[PlantillaLinea] = Field(default_factory=list)


class CoincidenciaMemoria(BaseModel):
    """Resultado de búsqueda en memoria del usuario con su nivel de similitud."""

    ejemplo: EjemploAprendizajeDB
    plantilla: PlantillaAsiento
    similitud: float


def normalizar_para_ml(texto: str) -> tuple[str, list[str]]:
    """Normaliza montos/porcentajes a marcadores y extrae tokens clave representativos."""
    norm = normalizar_texto(texto)
    norm = re.sub(r"\d+(?:[.,]\d+)?\s*%", " <PCT> ", norm)
    norm = re.sub(r"(?:s/\s*)?\d+(?:[.,]\d+)*\b", " <MONTO> ", norm)
    norm = re.sub(r"\s+", " ", norm).strip()

    tokens_raw = re.findall(r"[a-z]{3,}", norm.replace("<monto>", " ").replace("<pct>", " "))
    tokens_clave = sorted({t for t in tokens_raw if t not in _STOPWORDS})
    return norm, tokens_clave


def _resolver_base_igv_desde_datos(datos: DatosExtraidos, usa_igv: bool) -> tuple[Decimal, Decimal, Decimal]:
    """Obtiene (base, igv, total) consistente con los marcadores del texto."""
    assert datos.monto_principal is not None
    monto = redondear_moneda(datos.monto_principal)
    if datos.modo_igv == ModoIGV.SIN_IGV:
        return monto, Decimal("0.00"), monto
    if datos.modo_igv == ModoIGV.INCLUIDO:
        base, igv = desglosar_con_igv(monto)
        return base, igv, monto
    if datos.modo_igv == ModoIGV.ANADIR or usa_igv:
        igv = calcular_igv(monto)
        return monto, igv, monto + igv
    return monto, Decimal("0.00"), monto


def extraer_plantilla_desde_asiento(
    texto_original: str,
    tipo_operacion: str,
    asiento: Asiento,
) -> PlantillaAsiento:
    """Convierte un asiento confirmado/corregido en plantilla parametrizada."""
    datos = extraer_datos(texto_original)
    usa_igv = any(l.es_igv for l in asiento.lineas)

    base = Decimal("0.00")
    igv = Decimal("0.00")
    total = Decimal("0.00")
    if datos.monto_principal is not None and datos.monto_principal > Decimal("0"):
        base, igv, total = _resolver_base_igv_desde_datos(datos, usa_igv)

    lineas_tpl: list[PlantillaLinea] = []
    for linea in asiento.lineas:
        lado = LadoContable.DEBE if linea.debe > Decimal("0.00") else LadoContable.HABER
        monto = linea.debe if lado == LadoContable.DEBE else linea.haber
        factor = Decimal("1.0000")

        if linea.es_igv:
            rol = "IGV"
        elif datos.costo_ventas is not None and monto == redondear_moneda(datos.costo_ventas):
            rol = "COSTO_VENTAS"
        elif datos.intereses is not None and monto == redondear_moneda(datos.intereses):
            rol = "INTERESES"
        elif usa_igv and base > Decimal("0") and monto == base:
            rol = "BASE"
        elif usa_igv and total > Decimal("0") and monto == total:
            rol = "TOTAL"
        elif base > Decimal("0"):
            rol = "PROPORCION"
            factor = (monto / base).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
        else:
            rol = "BASE"

        lineas_tpl.append(
            PlantillaLinea(
                cuenta_codigo=linea.cuenta_codigo,
                lado=lado,
                rol_monto=rol,
                factor=str(factor),
                es_igv=linea.es_igv,
                actividad_flujo=linea.actividad_flujo,
                explicacion_base=linea.explicacion_monto,
            )
        )

    return PlantillaAsiento(
        tipo_operacion=tipo_operacion,
        usa_igv=usa_igv,
        glosa_base=asiento.glosa,
        lineas=lineas_tpl,
    )


def instanciar_plantilla(
    plantilla: PlantillaAsiento,
    numero_operacion: int,
    datos_nuevos: DatosExtraidos,
) -> Asiento | None:
    """Hidrata una plantilla aprendida con los montos de una nueva operación y aplica Capa 4."""
    if datos_nuevos.monto_principal is None or datos_nuevos.monto_principal <= Decimal("0"):
        return None

    catalogo = obtener_catalogo()
    base, igv, total = _resolver_base_igv_desde_datos(datos_nuevos, plantilla.usa_igv)

    montos_calculados: list[tuple[PlantillaLinea, Decimal]] = []
    for pl in plantilla.lineas:
        # Capa 4: valida antes que la cuenta sea permitida en asientos (rechaza 59, 71-79, etc.)
        catalogo.validar_para_asiento(pl.cuenta_codigo)

        if pl.rol_monto == "IGV":
            monto = igv
        elif pl.rol_monto == "COSTO_VENTAS":
            if datos_nuevos.costo_ventas is not None:
                monto = redondear_moneda(datos_nuevos.costo_ventas)
            elif datos_nuevos.porcentaje_costo_ventas is not None:
                monto = redondear_moneda(base * datos_nuevos.porcentaje_costo_ventas / Decimal("100"))
            else:
                monto = redondear_moneda(base * Decimal(pl.factor))
        elif pl.rol_monto == "INTERESES":
            monto = (
                redondear_moneda(datos_nuevos.intereses)
                if datos_nuevos.intereses is not None
                else redondear_moneda(base * Decimal(pl.factor))
            )
        elif pl.rol_monto == "TOTAL":
            monto = total
        elif pl.rol_monto == "PROPORCION":
            monto = redondear_moneda(base * Decimal(pl.factor))
        else:  # BASE
            monto = base

        if monto > Decimal("0.00"):
            montos_calculados.append((pl, monto))

    if len(montos_calculados) < 2:
        return None

    # Ajuste de 0.01 por redondeo en líneas proporcionales si fuese necesario
    suma_d = sum((m for pl, m in montos_calculados if pl.lado == LadoContable.DEBE), Decimal("0.00"))
    suma_h = sum((m for pl, m in montos_calculados if pl.lado == LadoContable.HABER), Decimal("0.00"))
    diff = suma_d - suma_h
    if diff != Decimal("0.00") and abs(diff) <= Decimal("0.05"):
        lado_ajuste = LadoContable.HABER if diff > Decimal("0.00") else LadoContable.DEBE
        for i in range(len(montos_calculados) - 1, -1, -1):
            pl_i, m_i = montos_calculados[i]
            if pl_i.lado == lado_ajuste and pl_i.rol_monto == "PROPORCION":
                montos_calculados[i] = (pl_i, m_i + abs(diff))
                break

    lineas: list[LineaAsiento] = []
    for pl, monto in montos_calculados:
        exp = f"{pl.explicacion_base} [aprendido: S/ {monto:.2f}]"
        if pl.lado == LadoContable.DEBE:
            lineas.append(
                LineaAsiento(
                    cuenta_codigo=pl.cuenta_codigo,
                    debe=monto,
                    explicacion_monto=exp,
                    es_igv=pl.es_igv,
                    actividad_flujo=pl.actividad_flujo,
                )
            )
        else:
            lineas.append(
                LineaAsiento(
                    cuenta_codigo=pl.cuenta_codigo,
                    haber=monto,
                    explicacion_monto=exp,
                    es_igv=pl.es_igv,
                    actividad_flujo=pl.actividad_flujo,
                )
            )

    return Asiento(
        numero_operacion=numero_operacion,
        glosa=plantilla.glosa_base,
        lineas=lineas,
    )


class MemoriaUsuario:
    """Gestiona el almacenamiento y recuperación prioritaria de correcciones del usuario."""

    def __init__(self, repo: AprendizajeRepository) -> None:
        self.repo = repo

    def registrar_ejemplo(
        self,
        texto_original: str,
        tipo_operacion: TipoOperacion | str,
        asiento: Asiento,
        *,
        fue_corregido: bool = True,
    ) -> int:
        """Guarda una operación confirmada/corregida como ejemplo prioritario."""
        tipo_str = tipo_operacion.value if isinstance(tipo_operacion, TipoOperacion) else str(tipo_operacion)
        norm, tokens = normalizar_para_ml(texto_original)
        plantilla = extraer_plantilla_desde_asiento(texto_original, tipo_str, asiento)
        peso = 4.0 if fue_corregido else 1.5
        return self.repo.guardar_ejemplo(
            texto_original=texto_original,
            texto_normalizado=norm,
            tokens_clave=tokens,
            tipo_operacion=tipo_str,
            plantilla_json=plantilla.model_dump_json(),
            fue_corregido=fue_corregido,
            peso=peso,
        )

    def buscar_similar(
        self,
        texto: str,
        *,
        umbral: float = UMBRAL_SIMILITUD_MEMORIA,
    ) -> CoincidenciaMemoria | None:
        """Busca en memoria un ejemplo similar priorizando correcciones recientes."""
        ejemplos = self.repo.listar_ejemplos_activos()
        if not ejemplos:
            return None

        norm_q, tokens_q = normalizar_para_ml(texto)
        set_q = set(tokens_q)
        corpus = [norm_q] + [ej.texto_normalizado for ej in ejemplos]

        vec = TfidfVectorizer(ngram_range=(1, 2))
        matriz = vec.fit_transform(corpus)
        similitudes_coseno = cosine_similarity(matriz[0:1], matriz[1:])[0]

        mejor: CoincidenciaMemoria | None = None
        mejor_score = -1.0
        for idx, ej in enumerate(ejemplos):
            cos = float(similitudes_coseno[idx])
            set_e = set(ej.tokens_clave)
            union = len(set_q | set_e)
            jaccard = (len(set_q & set_e) / union) if union > 0 else 0.0
            score = 0.65 * cos + 0.35 * jaccard
            if ej.fue_corregido:
                score = min(1.0, score + 0.05)

            if score >= umbral and score > mejor_score:
                mejor_score = score
                mejor = CoincidenciaMemoria(
                    ejemplo=ej,
                    plantilla=PlantillaAsiento.model_validate_json(ej.plantilla_json),
                    similitud=round(score, 4),
                )

        return mejor
