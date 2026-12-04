"""Módulo NLP: segmentación, extracción determinista y Capa 1 de reglas."""

from contabilidad.nlp.extractor import (
    DatosExtraidos,
    ModalidadPago,
    ModoIGV,
    extraer_datos,
    normalizar_texto,
    parsear_numero_monetario,
)
from contabilidad.nlp.rules import (
    ResultadoRegla,
    TipoOperacion,
    clasificar_operacion,
    generar_asiento_desde_operacion,
    procesar_enunciado,
)
from contabilidad.nlp.splitter import parsear_excluidas, separar_enunciado

__all__ = [
    "DatosExtraidos",
    "ModalidadPago",
    "ModoIGV",
    "ResultadoRegla",
    "TipoOperacion",
    "clasificar_operacion",
    "extraer_datos",
    "generar_asiento_desde_operacion",
    "normalizar_texto",
    "parsear_excluidas",
    "parsear_numero_monetario",
    "procesar_enunciado",
    "separar_enunciado",
]
