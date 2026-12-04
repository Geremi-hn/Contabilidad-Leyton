"""Capa 2: Clasificador supervisado TF-IDF + LogisticRegression con scikit-learn."""

from __future__ import annotations

from pathlib import Path
from typing import Sequence

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline

from contabilidad.ml.memory import normalizar_para_ml
from contabilidad.nlp.rules import TipoOperacion


class ModeloOperacionesML:
    """Envuelve un pipeline scikit-learn para predecir TipoOperacion y su confianza."""

    def __init__(self) -> None:
        self.pipeline: Pipeline = Pipeline(
            [
                (
                    "tfidf",
                    TfidfVectorizer(
                        ngram_range=(1, 2),
                        sublinear_tf=True,
                        min_df=1,
                    ),
                ),
                (
                    "clf",
                    LogisticRegression(
                        max_iter=1000,
                        C=4.0,
                        class_weight="balanced",
                    ),
                ),
            ]
        )
        self.entrenado: bool = False

    def entrenar(
        self,
        textos: Sequence[str],
        etiquetas: Sequence[str],
        pesos: Sequence[float] | None = None,
    ) -> None:
        """Entrena el clasificador normalizando montos/porcentajes de cada texto."""
        textos_norm = [normalizar_para_ml(t)[0] for t in textos]
        kwargs = {"clf__sample_weight": list(pesos)} if pesos is not None else {}
        self.pipeline.fit(textos_norm, list(etiquetas), **kwargs)
        self.entrenado = True

    def predecir(self, texto: str) -> tuple[TipoOperacion, float]:
        """Devuelve (TipoOperacion predicho, probabilidad máxima) para un texto."""
        if not self.entrenado:
            return TipoOperacion.DESCONOCIDA, 0.0
        norm = normalizar_para_ml(texto)[0]
        probs = self.pipeline.predict_proba([norm])[0]
        clases = self.pipeline.classes_
        idx_max = int(probs.argmax())
        etiqueta = str(clases[idx_max])
        confianza = float(probs[idx_max])
        try:
            tipo = TipoOperacion(etiqueta)
        except ValueError:
            tipo = TipoOperacion.DESCONOCIDA
        return tipo, confianza

    def evaluar_accuracy(self, textos: Sequence[str], etiquetas: Sequence[str]) -> float:
        """Calcula exactitud (accuracy) sobre un conjunto etiquetado."""
        if not self.entrenado or not textos:
            return 0.0
        aciertos = 0
        for texto, real in zip(textos, etiquetas):
            pred, _ = self.predecir(texto)
            if pred.value == real:
                aciertos += 1
        return aciertos / len(textos)

    def guardar(self, ruta: Path | str) -> None:
        """Persiste el modelo entrenado en disco con joblib."""
        destino = Path(ruta)
        destino.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(self, destino)

    @classmethod
    def cargar(cls, ruta: Path | str) -> ModeloOperacionesML:
        """Carga un modelo serializado desde disco."""
        modelo = joblib.load(Path(ruta))
        assert isinstance(modelo, ModeloOperacionesML)
        return modelo
