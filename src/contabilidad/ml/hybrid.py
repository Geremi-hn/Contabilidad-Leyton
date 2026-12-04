"""Orquestador híbrido de aprendizaje: Capa 3 (Memoria) -> Capa 2 (ML) -> Capa 1 (Reglas) -> Capa 4 (Duras)."""

from __future__ import annotations

from decimal import Decimal
from enum import Enum
from pathlib import Path

from contabilidad.config import (
    CUENTA_MERCADERIAS,
    UMBRAL_CONFIANZA_ML,
    UMBRAL_SIMILITUD_MEMORIA,
)
from contabilidad.db.autorizacion import Actor, exigir_permiso
from contabilidad.db.database import DatabaseManager
from contabilidad.db.repositories import (
    AprendizajeRepository,
    EjemploAprendizajeDB,
    VersionModeloDB,
)
from contabilidad.domain.exceptions import ContabilidadError
from contabilidad.domain.permisos import Permiso
from contabilidad.domain.models import (
    Asiento,
    CategoriaSupuesto,
    Operacion,
    SaldoInicial,
    Supuesto,
)
from contabilidad.ml.memory import MemoriaUsuario, instanciar_plantilla
from contabilidad.ml.versioning import GestorModelosML
from contabilidad.nlp.extractor import extraer_datos
from contabilidad.nlp.rules import (
    ResultadoRegla,
    TipoOperacion,
    actualizar_saldos_acumulados,
    clasificar_operacion,
    generar_asiento_para_tipo,
    inicializar_saldos_acumulados,
)
from contabilidad.nlp.splitter import parsear_excluidas, separar_enunciado


class FuentePrediccion(str, Enum):
    """Origen de la sugerencia automática mostrada al usuario."""

    MEMORIA = "MEMORIA"
    ML = "ML"
    REGLAS = "REGLAS"
    MANUAL = "MANUAL"


class ResultadoHibrido(ResultadoRegla):
    """Extiende ResultadoRegla con metadatos de ML y memoria."""

    fuente_prediccion: FuentePrediccion = FuentePrediccion.REGLAS
    version_modelo: str = "v000"
    ejemplo_memoria_id: int | None = None
    similitud_memoria: float | None = None


class MotorAprendizajeHibrido:
    """Combina memoria prioritaria, modelo ML TF-IDF, reglas base y validaciones duras."""

    def __init__(
        self,
        *,
        db_path: Path | str | None = None,
        models_dir: Path | None = None,
        seed_path: Path | None = None,
    ) -> None:
        self.db = DatabaseManager(db_path=db_path)
        self.repo = AprendizajeRepository(self.db)
        self.memoria = MemoriaUsuario(self.repo)
        self.gestor = GestorModelosML(
            self.repo,
            models_dir=models_dir,
            seed_path=seed_path,
        )
        self.gestor.asegurar_modelo_inicial()

    def predecir_operacion(
        self,
        operacion: Operacion,
        *,
        saldos_iniciales: list[SaldoInicial] | None = None,
        saldos_acumulados: dict[str, Decimal] | None = None,
        compras_acumuladas: Decimal = Decimal("0.00"),
        igv_por_defecto: bool = False,
        meses_periodo: int = 1,
        umbral_memoria: float = UMBRAL_SIMILITUD_MEMORIA,
        umbral_ml: float = UMBRAL_CONFIANZA_ML,
    ) -> ResultadoHibrido:
        """Predice tipo y asiento aplicando prioridad Memoria -> ML -> Reglas + Capa 4."""
        datos = extraer_datos(operacion.texto)
        modelo, version = self.gestor.cargar_modelo_activo()

        if operacion.excluida:
            return ResultadoHibrido(
                operacion=operacion,
                tipo_operacion=TipoOperacion.DESCONOCIDA,
                confianza=1.0,
                datos_extraidos=datos,
                asiento=None,
                supuestos=[
                    Supuesto(
                        categoria=CategoriaSupuesto.EXCLUSION,
                        referencia=operacion.simbolo_ref,
                        descripcion=f"Operación {operacion.simbolo_ref} excluida; no genera asiento.",
                    )
                ],
                regla_aplicada="operacion_excluida",
                fuente_prediccion=FuentePrediccion.REGLAS,
                version_modelo=version.version_tag,
            )

        # 1. Capa 3: Memoria prioritaria del usuario
        coincidencia = self.memoria.buscar_similar(operacion.texto, umbral=umbral_memoria)
        if coincidencia is not None:
            try:
                asiento_mem = instanciar_plantilla(
                    coincidencia.plantilla,
                    operacion.numero_original,
                    datos,
                )
            except ContabilidadError:
                asiento_mem = None

            if asiento_mem is not None:
                try:
                    tipo_mem = TipoOperacion(coincidencia.plantilla.tipo_operacion)
                except ValueError:
                    tipo_mem = TipoOperacion.DESCONOCIDA
                return ResultadoHibrido(
                    operacion=operacion,
                    tipo_operacion=tipo_mem,
                    confianza=min(0.99, coincidencia.similitud),
                    datos_extraidos=datos,
                    asiento=asiento_mem,
                    supuestos=[],
                    regla_aplicada=f"memoria_usuario#{coincidencia.ejemplo.id}",
                    fuente_prediccion=FuentePrediccion.MEMORIA,
                    version_modelo=version.version_tag,
                    ejemplo_memoria_id=coincidencia.ejemplo.id,
                    similitud_memoria=coincidencia.similitud,
                )

        # 2. Capa 1 (Reglas) y Capa 2 (ML TF-IDF)
        tipo_regla, conf_regla, nombre_regla = clasificar_operacion(datos)
        tipo_ml, conf_ml = modelo.predecir(operacion.texto)

        if tipo_regla == TipoOperacion.DESCONOCIDA and conf_ml >= umbral_ml and tipo_ml != TipoOperacion.DESCONOCIDA:
            tipo_final = tipo_ml
            confianza_final = round(conf_ml, 4)
            fuente = FuentePrediccion.ML
            regla_usada = f"ml_{version.version_tag}"
        elif tipo_regla != TipoOperacion.DESCONOCIDA:
            tipo_final = tipo_regla
            fuente = (
                FuentePrediccion.ML
                if (tipo_ml == tipo_regla and conf_ml >= umbral_ml)
                else FuentePrediccion.REGLAS
            )
            confianza_final = round(max(conf_regla, conf_ml) if tipo_ml == tipo_regla else conf_regla, 4)
            regla_usada = nombre_regla
        else:
            tipo_final = tipo_ml if conf_ml >= 0.35 else TipoOperacion.DESCONOCIDA
            confianza_final = round(conf_ml, 4)
            fuente = FuentePrediccion.ML if tipo_final != TipoOperacion.DESCONOCIDA else FuentePrediccion.REGLAS
            regla_usada = "baja_confianza"

        asiento, supuestos = generar_asiento_para_tipo(
            operacion,
            tipo_final,
            datos,
            saldos_iniciales=saldos_iniciales,
            saldos_acumulados=saldos_acumulados,
            compras_acumuladas=compras_acumuladas,
            igv_por_defecto=igv_por_defecto,
            meses_periodo=meses_periodo,
        )
        if asiento is None and tipo_final != TipoOperacion.DESCONOCIDA:
            confianza_final = min(confianza_final, 0.35)

        return ResultadoHibrido(
            operacion=operacion,
            tipo_operacion=tipo_final,
            confianza=confianza_final,
            datos_extraidos=datos,
            asiento=asiento,
            supuestos=supuestos,
            regla_aplicada=regla_usada,
            fuente_prediccion=fuente,
            version_modelo=version.version_tag,
        )

    def predecir_enunciado(
        self,
        texto: str,
        *,
        excluidas: str | list[int] | None = None,
        saldos_iniciales: list[SaldoInicial] | None = None,
        igv_por_defecto: bool = False,
        meses_periodo: int = 1,
    ) -> list[ResultadoHibrido]:
        """Segmenta el enunciado y predice cada operación con el motor híbrido."""
        lista_excluidas = (
            parsear_excluidas(excluidas) if isinstance(excluidas, str) else list(excluidas or [])
        )
        operaciones = separar_enunciado(texto, excluidas=lista_excluidas)

        resultados: list[ResultadoHibrido] = []
        compras_20 = Decimal("0.00")
        saldos_acum = inicializar_saldos_acumulados(saldos_iniciales)
        for op in operaciones:
            res = self.predecir_operacion(
                op,
                saldos_iniciales=saldos_iniciales,
                saldos_acumulados=saldos_acum,
                compras_acumuladas=compras_20,
                igv_por_defecto=igv_por_defecto,
                meses_periodo=meses_periodo,
            )
            if res.asiento is not None:
                compras_20 += sum(
                    (l.debe for l in res.asiento.lineas if l.cuenta_codigo == CUENTA_MERCADERIAS),
                    Decimal("0.00"),
                )
                actualizar_saldos_acumulados(saldos_acum, res.asiento)
            resultados.append(res)
        return resultados

    def aprender_de_confirmacion(
        self,
        texto_original: str,
        tipo_operacion: TipoOperacion | str,
        asiento_confirmado: Asiento,
        *,
        fue_editado: bool,
        actor: Actor | None,
    ) -> VersionModeloDB:
        """Registra la confirmación/corrección en memoria y reentrena el modelo ML (requiere ml.aprender)."""
        actor = exigir_permiso(self.db, actor, Permiso.ML_APRENDER, "ml:aprender")
        self.memoria.registrar_ejemplo(
            texto_original=texto_original,
            tipo_operacion=tipo_operacion,
            asiento=asiento_confirmado,
            fue_corregido=fue_editado,
        )
        nota = "Corrección editada por usuario" if fue_editado else "Confirmación validada"
        return self.gestor.reentrenar_incremental(notas=nota, actor=actor)

    def listar_ejemplos(self) -> list[EjemploAprendizajeDB]:
        return self.repo.listar_ejemplos_activos()

    def listar_versiones(self) -> list[VersionModeloDB]:
        return self.repo.listar_versiones()

    def obtener_version_activa(self) -> VersionModeloDB:
        return self.gestor.asegurar_modelo_inicial()

    def restaurar_version(self, version_tag: str, *, actor: Actor) -> VersionModeloDB:
        return self.gestor.restaurar_version(version_tag, actor=actor)

    def restaurar_version_anterior(self, *, actor: Actor) -> VersionModeloDB:
        return self.gestor.restaurar_version_anterior(actor=actor)

    def borrar_aprendizaje(self, *, actor: Actor) -> VersionModeloDB:
        return self.gestor.borrar_aprendizaje(actor=actor)
