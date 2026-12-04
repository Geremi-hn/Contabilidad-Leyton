"""Constantes globales y rutas de configuración del motor contable."""

from decimal import Decimal
import os
from pathlib import Path
import sys

# Detección de ejecución congelada (PyInstaller) vs. desarrollo
ES_CONGELADO = bool(getattr(sys, "frozen", False))
RAIZ_PROYECTO = Path(__file__).resolve().parents[2]
RUTA_RECURSOS = (
    Path(getattr(sys, "_MEIPASS", RAIZ_PROYECTO)) if ES_CONGELADO else RAIZ_PROYECTO
)
RUTA_APP = RUTA_RECURSOS / "app.py"
RUTA_DATA = RUTA_RECURSOS / "data"
RUTA_CATALOGO_PCGE = RUTA_DATA / "pcge_catalogo.json"
RUTA_SEED_OPERACIONES = RUTA_DATA / "seed_operaciones.json"

_RUTA_DATOS_PERSISTENTES = (
    Path(sys.executable).resolve().parent / "datos_contabilidad"
    if ES_CONGELADO
    else RAIZ_PROYECTO / "data"
)
RUTA_DB = _RUTA_DATOS_PERSISTENTES / "contabilidad.db"
RUTA_MODELOS_ML = _RUTA_DATOS_PERSISTENTES / "models"


def obtener_ruta_db() -> Path:
    """Devuelve la ruta de SQLite, permitiendo override por variable de entorno."""
    override = os.environ.get("CONTABILIDAD_DB_PATH", "").strip()
    return Path(override) if override else RUTA_DB


def obtener_ruta_modelos_ml() -> Path:
    """Devuelve la carpeta de artefactos ML, permitiendo override por variable de entorno."""
    override = os.environ.get("CONTABILIDAD_MODELS_DIR", "").strip()
    return Path(override) if override else RUTA_MODELOS_ML

# Umbrales del motor híbrido de aprendizaje
UMBRAL_SIMILITUD_MEMORIA = 0.65
UMBRAL_CONFIANZA_ML = 0.55
UMBRAL_CONFIANZA_BAJA = 0.55

# Parámetros contables y de precisión
TASA_IGV = Decimal("0.18")
PRECISION_MONEDA = Decimal("0.01")

# Cuentas clave del PCGE (2 dígitos)
CUENTA_EFECTIVO = "10"
CUENTA_IGV = "40"
CUENTA_COMPRAS = "60"
CUENTA_VARIACION_INVENTARIOS = "61"
CUENTA_COSTO_VENTAS = "69"
CUENTA_VENTAS = "70"
CUENTA_MERCADERIAS = "20"
CUENTA_PROVEEDORES = "42"
CUENTA_CLIENTES = "12"
CUENTA_CAPITAL = "50"
CUENTA_RESULTADOS_ACUMULADOS = "59"

# Cuentas correctoras de activo (saldo acreedor en balances)
CUENTAS_CORRECTORAS_BALANCE = frozenset({"19", "29", "36", "39"})

# Cuentas excluidas estrictamente del cálculo de ratios financieros (regla 13)
CUENTAS_EXCLUIDAS_RATIOS = frozenset({"19", "29", "39"})

# Monedas: el motor contable trabaja siempre en la moneda base (soles). Las monedas extranjeras solo
# sirven para mostrar equivalentes con el tipo de cambio registrado por el administrador.
MONEDA_BASE = "PEN"
MONEDAS_EXTRANJERAS: tuple[str, ...] = ("USD", "EUR", "GBP", "JPY", "CHF", "CNY")
DECIMALES_TASA_MAX = 6
