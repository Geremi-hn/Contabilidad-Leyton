"""Pruebas automáticas de la FASE 4: Aprendizaje híbrido, memoria prioritaria y versionado ML."""

from decimal import Decimal
from pathlib import Path
import pytest

from conftest import crear_usuarios_y_actor
from contabilidad.domain import (
    Asiento,
    CuentaInvalidaError,
    LadoContable,
    LineaAsiento,
    Operacion,
)
from contabilidad.engine import crear_asiento_manual
from contabilidad.ml import (
    FuentePrediccion,
    MotorAprendizajeHibrido,
    PlantillaAsiento,
    PlantillaLinea,
    instanciar_plantilla,
    normalizar_para_ml,
)
from contabilidad.nlp import TipoOperacion, extraer_datos
from contabilidad.ui import SesionCaso


def _admin(motor: MotorAprendizajeHibrido):
    """Actor administrador real (login contra la BD temporal del motor)."""
    return crear_usuarios_y_actor(motor.db, "admin")


def _motor_aislado(tmp_path: Path) -> MotorAprendizajeHibrido:
    return MotorAprendizajeHibrido(
        db_path=tmp_path / "test_contabilidad.db",
        models_dir=tmp_path / "models",
    )


# ---------------------------------------------------------------------------
# 1. Inicialización SQLite y modelo semilla v000
# ---------------------------------------------------------------------------

def test_inicializacion_sqlite_y_modelo_semilla_v000(tmp_path: Path):
    motor = _motor_aislado(tmp_path)
    activa = motor.obtener_version_activa()
    assert activa.version_tag == "v000"
    assert activa.num_ejemplos_total >= 45
    assert Path(activa.ruta_artefacto).is_file()

    norm, tokens = normalizar_para_ml("Se compra mercaderías por S/ 2,500 más 18% IGV")
    assert "<MONTO>" in norm
    assert "<PCT>" in norm
    assert "mercaderias" in tokens

    pred = motor.predecir_operacion(
        Operacion(numero_original=1, texto="Se compra mercaderías por S/ 1,200 añadir IGV")
    )
    assert pred.asiento is not None and pred.asiento.esta_cuadrado
    assert pred.version_modelo == "v000"


# ---------------------------------------------------------------------------
# 2. Aprendizaje prioritario tras corrección (criterio principal Fase 4)
# ---------------------------------------------------------------------------

def test_correccion_aprendida_prioriza_memoria_en_frase_parecida(tmp_path: Path):
    motor = _motor_aislado(tmp_path)

    # Frase inicialmente ambigua para reglas base ("capacitación técnica")
    texto_1 = "Se paga capacitación técnica del personal por S/ 2,000 en efectivo"
    pred_antes = motor.predecir_operacion(Operacion(numero_original=1, texto=texto_1))
    assert pred_antes.fuente_prediccion != FuentePrediccion.MEMORIA

    # Usuario corrige a Debe 62 / Haber 10 y confirma
    asiento_corregido = crear_asiento_manual(
        numero_operacion=1,
        glosa="Capacitación técnica del personal",
        lineas=[
            LineaAsiento(cuenta_codigo="62", debe="2000", explicacion_monto="Gasto de capacitación personal"),
            LineaAsiento(cuenta_codigo="10", haber="2000", explicacion_monto="Pago en efectivo"),
        ],
    )
    v1 = motor.aprender_de_confirmacion(
        texto_1,
        TipoOperacion.PLANILLA_REMUNERACIONES,
        asiento_corregido,
        fue_editado=True,
        actor=_admin(motor),
    )
    assert v1.version_tag == "v001"
    assert v1.num_correcciones == 1
    assert 0.0 <= v1.accuracy_antes <= 1.0
    assert v1.accuracy_despues >= v1.accuracy_antes

    # Nueva frase parecida con otro monto -> debe proponer directamente la versión corregida
    texto_2 = "Se paga capacitación técnica del personal por S/ 4,500 en efectivo"
    pred_despues = motor.predecir_operacion(Operacion(numero_original=2, texto=texto_2))
    assert pred_despues.fuente_prediccion == FuentePrediccion.MEMORIA
    assert pred_despues.asiento is not None and pred_despues.asiento.esta_cuadrado
    assert pred_despues.asiento.referencia == "②"
    debe_62 = next(l for l in pred_despues.asiento.lineas if l.cuenta_codigo == "62")
    haber_10 = next(l for l in pred_despues.asiento.lineas if l.cuenta_codigo == "10")
    assert debe_62.debe == Decimal("4500.00")
    assert haber_10.haber == Decimal("4500.00")


def test_correccion_con_igv_recalcula_base_igv_y_total_en_frase_nueva(tmp_path: Path):
    motor = _motor_aislado(tmp_path)
    texto_1 = "Se paga membresía gremial empresarial por S/ 1,000 añadir IGV en efectivo"
    asiento_corr = crear_asiento_manual(
        numero_operacion=1,
        glosa="Membresía gremial con IGV",
        lineas=[
            LineaAsiento(cuenta_codigo="65", debe="1000", explicacion_monto="Base membresía"),
            LineaAsiento(cuenta_codigo="40", debe="180", explicacion_monto="IGV 18%", es_igv=True),
            LineaAsiento(cuenta_codigo="10", haber="1180", explicacion_monto="Pago en efectivo"),
        ],
    )
    motor.aprender_de_confirmacion(
        texto_1,
        TipoOperacion.GASTO_SERVICIOS,
        asiento_corr,
        fue_editado=True,
        actor=_admin(motor),
    )

    texto_2 = "Se paga membresía gremial empresarial por S/ 2,500 añadir IGV en efectivo"
    pred = motor.predecir_operacion(Operacion(numero_original=3, texto=texto_2))
    assert pred.fuente_prediccion == FuentePrediccion.MEMORIA
    assert pred.asiento is not None and pred.asiento.esta_cuadrado
    assert next(l for l in pred.asiento.lineas if l.cuenta_codigo == "65").debe == Decimal("2500.00")
    assert next(l for l in pred.asiento.lineas if l.cuenta_codigo == "40").debe == Decimal("450.00")
    assert next(l for l in pred.asiento.lineas if l.cuenta_codigo == "10").haber == Decimal("2950.00")


# ---------------------------------------------------------------------------
# 3. Inviolabilidad de reglas duras (Capa 4)
# ---------------------------------------------------------------------------

def test_plantilla_aprendida_nunca_viola_reglas_duras():
    datos = extraer_datos("Pago diverso por S/ 1,000")
    for codigo_prohibido in ("59", "75"):
        plantilla_invalida = PlantillaAsiento(
            tipo_operacion="OTRO",
            glosa_base="Intento prohibido",
            lineas=[
                PlantillaLinea(
                    cuenta_codigo="10",
                    lado=LadoContable.DEBE,
                    rol_monto="BASE",
                    explicacion_base="Efectivo",
                ),
                PlantillaLinea(
                    cuenta_codigo=codigo_prohibido,
                    lado=LadoContable.HABER,
                    rol_monto="BASE",
                    explicacion_base="Cuenta prohibida",
                ),
            ],
        )
        with pytest.raises(CuentaInvalidaError):
            instanciar_plantilla(plantilla_invalida, 1, datos)


# ---------------------------------------------------------------------------
# 4. Versionado, rollback y borrado de aprendizaje
# ---------------------------------------------------------------------------

def test_versionado_restaurar_anterior_y_borrar_aprendizaje(tmp_path: Path):
    motor = _motor_aislado(tmp_path)
    asiento = crear_asiento_manual(
        numero_operacion=1,
        glosa="Suscripción técnica",
        lineas=[
            LineaAsiento(cuenta_codigo="65", debe="500", explicacion_monto="Gasto"),
            LineaAsiento(cuenta_codigo="10", haber="500", explicacion_monto="Efectivo"),
        ],
    )
    v1 = motor.aprender_de_confirmacion(
        "Se paga suscripción técnica por S/ 500",
        TipoOperacion.GASTO_SERVICIOS,
        asiento,
        fue_editado=True,
        actor=_admin(motor),
    )
    assert v1.version_tag == "v001"
    assert len(motor.listar_ejemplos()) == 1
    assert len(motor.listar_versiones()) == 2

    # Rollback a versión anterior (v000)
    restaurada = motor.restaurar_version_anterior(actor=_admin(motor))
    assert restaurada.version_tag == "v000"
    assert motor.obtener_version_activa().version_tag == "v000"

    # Volver a v001 y luego borrar aprendizaje completo
    motor.restaurar_version("v001", actor=_admin(motor))
    assert motor.obtener_version_activa().version_tag == "v001"

    base = motor.borrar_aprendizaje(actor=_admin(motor))
    assert base.version_tag == "v000"
    assert motor.listar_ejemplos() == []


# ---------------------------------------------------------------------------
# 5. Integración end-to-end con SesionCaso
# ---------------------------------------------------------------------------

def test_sesion_caso_aprende_al_confirmar_edicion_y_mejora_siguiente_caso(tmp_path: Path):
    motor = _motor_aislado(tmp_path)

    sesion1 = SesionCaso.cargar_desde_enunciado(
        titulo="Caso 1",
        enunciado="① Se paga suscripción de revista contable por S/ 300 en efectivo.",
        motor=motor,
    )
    filas_editadas = [
        {"codigo": "65", "debe": 300.0, "haber": 0.0, "explicacion": "Suscripción contable"},
        {"codigo": "10", "debe": 0.0, "haber": 300.0, "explicacion": "Pago en efectivo"},
    ]
    sesion1.confirmar_operacion(
        0, filas_editadas, "Suscripción contable", motor=motor, actor=_admin(motor)
    )
    assert sesion1.ultima_version_ml is not None
    assert sesion1.ultima_version_ml["version_tag"] == "v001"

    # Nuevo caso con frase parecida y distinto monto -> ya propone 65 / 10 desde memoria
    sesion2 = SesionCaso.cargar_desde_enunciado(
        titulo="Caso 2",
        enunciado="① Se paga suscripción de revista contable por S/ 900 en efectivo.",
        motor=motor,
    )
    item = sesion2.items[0]
    assert item.fuente_prediccion == FuentePrediccion.MEMORIA.value
    assert item.asiento_sugerido is not None
    assert next(l for l in item.asiento_sugerido.lineas if l.cuenta_codigo == "65").debe == Decimal("900.00")
