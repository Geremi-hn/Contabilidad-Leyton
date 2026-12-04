"""Ejecución en segundo plano y caché de recursos pesados (ML, PDF y Excel) para una UI fluida."""

from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor
import hashlib
import json
import os
import threading
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from contabilidad.domain.models import Asiento
    from contabilidad.engine.assumptions import PaqueteEstadosFinancieros
    from contabilidad.engine.ratios import ReporteRatios
    from contabilidad.ml.hybrid import MotorAprendizajeHibrido
    from contabilidad.nlp.rules import TipoOperacion
    from contabilidad.ui.state import SesionCaso

_EXECUTOR_ML = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pcge-ml-bg")
_EXECUTOR_EXPORT = ThreadPoolExecutor(max_workers=2, thread_name_prefix="pcge-export-bg")

_MOTOR_LOCK = threading.Lock()
_MOTOR_CACHE: dict[tuple[str, str], Future[Any]] = {}

_EXPORT_LOCK = threading.Lock()
_EXPORT_FUTURES: dict[tuple[str, str], Future[bytes]] = {}
_MAX_EXPORT_CACHE = 8


def _clave_entorno_ml() -> tuple[str, str]:
    return (
        os.environ.get("CONTABILIDAD_DB_PATH", ""),
        os.environ.get("CONTABILIDAD_MODELS_DIR", ""),
    )


def _crear_motor_ml() -> MotorAprendizajeHibrido:
    from contabilidad.ml.hybrid import MotorAprendizajeHibrido

    return MotorAprendizajeHibrido()


def iniciar_precarga_motor_ml() -> None:
    """Inicia la carga del motor ML en segundo plano sin bloquear el primer pintado."""
    clave = _clave_entorno_ml()
    with _MOTOR_LOCK:
        if clave not in _MOTOR_CACHE:
            _MOTOR_CACHE[clave] = _EXECUTOR_ML.submit(_crear_motor_ml)


def obtener_motor_ml() -> MotorAprendizajeHibrido:
    """Devuelve el motor ML precargado (esperando solo si aún no termina su carga inicial)."""
    clave = _clave_entorno_ml()
    with _MOTOR_LOCK:
        fut = _MOTOR_CACHE.get(clave)
        if fut is None:
            fut = _EXECUTOR_ML.submit(_crear_motor_ml)
            _MOTOR_CACHE[clave] = fut
    return fut.result()


def aprender_en_segundo_plano(
    motor: MotorAprendizajeHibrido | None,
    *,
    texto_original: str,
    tipo_operacion: TipoOperacion,
    asiento_confirmado: Asiento,
    fue_editado: bool,
    sesion: SesionCaso | None = None,
) -> Future[Any] | None:
    """Ejecuta el reentrenamiento ML en segundo plano para no congelar el botón Confirmar."""
    if motor is None:
        return None

    def _tarea() -> Any:
        version = motor.aprender_de_confirmacion(
            texto_original=texto_original,
            tipo_operacion=tipo_operacion,
            asiento_confirmado=asiento_confirmado,
            fue_editado=fue_editado,
        )
        if sesion is not None:
            sesion.ultima_version_ml = version.model_dump()
        return version

    return _EXECUTOR_ML.submit(_tarea)


def calcular_huella_reportes(sesion: SesionCaso, cok_texto: str) -> str:
    """Calcula una huella determinística para cachear estados, ratios, PDF y Excel."""
    payload = {
        "titulo": sesion.titulo,
        "empresa": sesion.empresa,
        "periodo": sesion.periodo,
        "fecha_inicial": sesion.fecha_inicial,
        "fecha_caso": sesion.fecha_caso,
        "tasa_ir": str(sesion.tasa_ir_porcentaje),
        "cok": cok_texto.strip(),
        "si": [(s.cuenta_codigo, s.descripcion, str(s.monto), s.lado.value) for s in sesion.saldos_iniciales],
        "asientos": [
            (
                a.numero_operacion,
                a.glosa,
                [(l.cuenta_codigo, str(l.debe), str(l.haber), l.actividad_flujo.value) for l in a.lineas],
            )
            for a in sesion.asientos_confirmados()
        ],
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha1(raw).hexdigest()


def _limpiar_cache_exports_si_excede() -> None:
    if len(_EXPORT_FUTURES) <= _MAX_EXPORT_CACHE:
        return
    exceso = len(_EXPORT_FUTURES) - _MAX_EXPORT_CACHE
    for k in list(_EXPORT_FUTURES.keys())[:exceso]:
        _EXPORT_FUTURES.pop(k, None)


def precargar_exportaciones(
    huella: str,
    paquete: PaqueteEstadosFinancieros,
    reporte_ratios: ReporteRatios,
) -> None:
    """Lanza la generación de Excel y PDF en segundo plano sin bloquear el render de reportes."""
    with _EXPORT_LOCK:
        if (huella, "xlsx") not in _EXPORT_FUTURES:
            _EXPORT_FUTURES[(huella, "xlsx")] = _EXECUTOR_EXPORT.submit(
                _generar_excel, paquete, reporte_ratios
            )
        if (huella, "pdf") not in _EXPORT_FUTURES:
            _EXPORT_FUTURES[(huella, "pdf")] = _EXECUTOR_EXPORT.submit(
                _generar_pdf, paquete, reporte_ratios
            )
        _limpiar_cache_exports_si_excede()


def _generar_excel(paquete: PaqueteEstadosFinancieros, reporte_ratios: ReporteRatios) -> bytes:
    from contabilidad.export import exportar_excel_bytes

    return exportar_excel_bytes(paquete, reporte_ratios)


def _generar_pdf(paquete: PaqueteEstadosFinancieros, reporte_ratios: ReporteRatios) -> bytes:
    from contabilidad.export import exportar_pdf_bytes

    return exportar_pdf_bytes(paquete, reporte_ratios)


def obtener_excel_bytes(
    huella: str,
    paquete: PaqueteEstadosFinancieros,
    reporte_ratios: ReporteRatios,
) -> bytes:
    """Obtiene los bytes de Excel (ya precargados en segundo plano o generados bajo demanda)."""
    with _EXPORT_LOCK:
        fut = _EXPORT_FUTURES.get((huella, "xlsx"))
        if fut is None:
            fut = _EXECUTOR_EXPORT.submit(_generar_excel, paquete, reporte_ratios)
            _EXPORT_FUTURES[(huella, "xlsx")] = fut
    return fut.result()


def obtener_pdf_bytes(
    huella: str,
    paquete: PaqueteEstadosFinancieros,
    reporte_ratios: ReporteRatios,
) -> bytes:
    """Obtiene los bytes de PDF (ya precargados en segundo plano o generados bajo demanda)."""
    with _EXPORT_LOCK:
        fut = _EXPORT_FUTURES.get((huella, "pdf"))
        if fut is None:
            fut = _EXECUTOR_EXPORT.submit(_generar_pdf, paquete, reporte_ratios)
            _EXPORT_FUTURES[(huella, "pdf")] = fut
    return fut.result()
