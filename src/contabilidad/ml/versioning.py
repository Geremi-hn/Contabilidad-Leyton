"""Gestión de reentrenamiento incremental, métricas antes/después, versionado y reset."""

from __future__ import annotations

import json
from pathlib import Path

from contabilidad.config import RUTA_SEED_OPERACIONES, obtener_ruta_modelos_ml
from contabilidad.db.autorizacion import Actor, exigir_permiso
from contabilidad.db.repositories import AprendizajeRepository, VersionModeloDB
from contabilidad.domain.permisos import Permiso
from contabilidad.ml.classifier import ModeloOperacionesML


class GestorModelosML:
    """Administra versiones de modelos ML persistidos en disco y registrados en SQLite."""

    def __init__(
        self,
        repo: AprendizajeRepository,
        *,
        models_dir: Path | None = None,
        seed_path: Path | None = None,
    ) -> None:
        self.repo = repo
        self.models_dir = (
            Path(models_dir) if models_dir is not None else obtener_ruta_modelos_ml()
        )
        self.seed_path = Path(seed_path) if seed_path is not None else RUTA_SEED_OPERACIONES
        self.models_dir.mkdir(parents=True, exist_ok=True)
        self._modelo_cache: tuple[str, str, ModeloOperacionesML] | None = None

    def _cargar_semilla(self) -> tuple[list[str], list[str], list[float]]:
        registros = json.loads(self.seed_path.read_text(encoding="utf-8"))
        textos = [r["texto"] for r in registros]
        etiquetas = [r["tipo_operacion"] for r in registros]
        pesos = [1.0] * len(registros)
        return textos, etiquetas, pesos

    def asegurar_modelo_inicial(self) -> VersionModeloDB:
        """Entrena v000 con el dataset semilla si aún no existe una versión activa."""
        activa = self.repo.obtener_version_activa()
        if activa is not None and Path(activa.ruta_artefacto).is_file():
            return activa

        textos, etiquetas, pesos = self._cargar_semilla()
        modelo = ModeloOperacionesML()
        modelo.entrenar(textos, etiquetas, pesos)
        acc = modelo.evaluar_accuracy(textos, etiquetas)

        # Bootstrap interno (sin sesión): v000 al arrancar. Tag y artefacto se reservan de forma atómica.
        return self.repo._reservar_y_guardar_version(
            models_dir=self.models_dir,
            escribir_artefacto=modelo.guardar,
            actor=None,
            num_ejemplos_total=len(textos),
            num_correcciones=0,
            accuracy_antes=acc,
            accuracy_despues=acc,
            notas="Modelo semilla inicial",
            activar=True,
        )

    def cargar_modelo_activo(self) -> tuple[ModeloOperacionesML, VersionModeloDB]:
        """Devuelve el modelo cargado (cacheado en memoria) y los metadatos de la versión activa."""
        version = self.asegurar_modelo_inicial()
        if (
            self._modelo_cache is not None
            and self._modelo_cache[0] == version.version_tag
            and self._modelo_cache[1] == version.ruta_artefacto
        ):
            return self._modelo_cache[2], version
        modelo = ModeloOperacionesML.cargar(version.ruta_artefacto)
        self._modelo_cache = (version.version_tag, version.ruta_artefacto, modelo)
        return modelo, version

    def reentrenar_incremental(
        self,
        *,
        notas: str = "Reentrenamiento por retroalimentación",
        actor: Actor | None = None,
    ) -> VersionModeloDB:
        """Reentrena con semilla + ejemplos aprendidos, midiendo accuracy antes y después.

        Solo inserta una versión nueva (nunca sobrescribe artefactos). Exige ml.aprender: ``actor`` es
        obligatorio y se vuelve a validar aquí aunque el motor ya lo haya comprobado.
        """
        actor = exigir_permiso(self.repo.db, actor, Permiso.ML_APRENDER, "ml:reentrenar")
        modelo_anterior, _ = self.cargar_modelo_activo()
        textos_seed, etiquetas_seed, pesos_seed = self._cargar_semilla()
        ejemplos = self.repo.listar_ejemplos_activos()

        textos_usr = [e.texto_original for e in ejemplos]
        etiquetas_usr = [e.tipo_operacion for e in ejemplos]
        pesos_usr = [e.peso for e in ejemplos]

        # Conjunto de evaluación: correcciones del usuario (si existen) + semilla
        eval_textos = textos_usr if textos_usr else textos_seed
        eval_etiquetas = etiquetas_usr if etiquetas_usr else etiquetas_seed

        acc_antes = modelo_anterior.evaluar_accuracy(eval_textos, eval_etiquetas)

        nuevo_modelo = ModeloOperacionesML()
        nuevo_modelo.entrenar(
            textos_seed + textos_usr,
            etiquetas_seed + etiquetas_usr,
            pesos_seed + pesos_usr,
        )
        acc_despues = nuevo_modelo.evaluar_accuracy(eval_textos, eval_etiquetas)

        num_correcciones = sum(1 for e in ejemplos if e.fue_corregido)
        version = self.repo.reservar_y_guardar_version(
            models_dir=self.models_dir,
            escribir_artefacto=nuevo_modelo.guardar,
            num_ejemplos_total=len(textos_seed) + len(ejemplos),
            num_correcciones=num_correcciones,
            accuracy_antes=round(acc_antes, 4),
            accuracy_despues=round(acc_despues, 4),
            notas=notas,
            activar=True,
            actor=actor,
        )
        self._modelo_cache = (version.version_tag, version.ruta_artefacto, nuevo_modelo)
        return version

    def restaurar_version(self, version_tag: str, *, actor: Actor) -> VersionModeloDB:
        """Activa una versión específica previamente guardada. Requiere ml.restaurar_version."""
        actor = exigir_permiso(self.repo.db, actor, Permiso.ML_RESTAURAR_VERSION, f"ml:{version_tag}")
        self._modelo_cache = None
        return self.repo.activar_version(version_tag, actor=actor)

    def restaurar_version_anterior(self, *, actor: Actor) -> VersionModeloDB:
        """Vuelve a la versión inmediatamente anterior a la activa. Requiere ml.restaurar_version."""
        actor = exigir_permiso(self.repo.db, actor, Permiso.ML_RESTAURAR_VERSION, "ml:anterior")
        self._modelo_cache = None
        versiones = self.repo.listar_versiones()
        if len(versiones) < 2:
            return self.asegurar_modelo_inicial()
        idx_actual = next((i for i, v in enumerate(versiones) if v.es_activa), 0)
        siguiente_idx = min(idx_actual + 1, len(versiones) - 1)
        return self.repo.activar_version(versiones[siguiente_idx].version_tag, actor=actor)

    def borrar_aprendizaje(self, *, actor: Actor) -> VersionModeloDB:
        """Limpia los ejemplos aprendidos del usuario y restaura el modelo base v000. Requiere ml.reset."""
        actor = exigir_permiso(self.repo.db, actor, Permiso.ML_RESET, "ml:reset")
        self._modelo_cache = None
        self.repo.desactivar_ejemplos(actor=actor)
        versiones = self.repo.listar_versiones()
        if any(v.version_tag == "v000" for v in versiones):
            # Se vuelve a exigir ml.reset dentro de la activación (defensa en profundidad).
            return self.repo._activar_version_interno("v000", actor=actor)
        return self.asegurar_modelo_inicial()
