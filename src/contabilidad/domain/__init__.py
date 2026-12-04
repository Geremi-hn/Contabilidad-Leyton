"""Módulo de dominio: catálogo PCGE, modelos, referencias y validadores."""

from contabilidad.domain.exceptions import (
    ContabilidadError,
    ConteoOperacionesError,
    CuentaInvalidaError,
    OperacionExcluidaError,
    PartidaDobleError,
    ReglaContableError,
)
from contabilidad.domain.models import (
    ActividadFlujo,
    Asiento,
    CasoContable,
    CategoriaSupuesto,
    LineaAsiento,
    Operacion,
    SaldoInicial,
    Supuesto,
    TipoAsiento,
)
from contabilidad.domain.pcge import (
    CatalogoPCGE,
    CuentaPCGE,
    GrupoRatio,
    LadoContable,
    NaturalezaCuenta,
    obtener_catalogo,
)
from contabilidad.domain.referencias import (
    circulo_a_numero,
    es_referencia_circulo,
    letra_saldo_inicial,
    numero_a_circulo,
)

__all__ = [
    "ActividadFlujo",
    "Asiento",
    "CasoContable",
    "CatalogoPCGE",
    "CategoriaSupuesto",
    "ContabilidadError",
    "ConteoOperacionesError",
    "CuentaInvalidaError",
    "CuentaPCGE",
    "GrupoRatio",
    "LadoContable",
    "LineaAsiento",
    "NaturalezaCuenta",
    "Operacion",
    "OperacionExcluidaError",
    "PartidaDobleError",
    "ReglaContableError",
    "SaldoInicial",
    "Supuesto",
    "TipoAsiento",
    "circulo_a_numero",
    "es_referencia_circulo",
    "letra_saldo_inicial",
    "numero_a_circulo",
    "obtener_catalogo",
]
