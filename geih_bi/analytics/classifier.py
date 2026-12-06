"""Probabilidad de estar desempleado según el perfil de una persona (HU 28).

Todas las variables del perfil son categóricas y están en el cubo, así que el modelo se entrena sobre
celdas agregadas en lugar de personas: cada celda (sexo × edad × educación × departamento × zona)
aporta una fila "desocupado" con peso ``w_dsi`` y una fila "ocupado" con peso ``w_oci``. Una regresión
logística ponderada sobre esas filas es equivalente a entrenarla sobre toda la fuerza de trabajo
expandida con FEX_C18, con una fracción del costo.

La validación es temporal: se entrena con los meses anteriores a los últimos 12 y se mide el AUC
(ponderado) sobre esos 12 meses. La importancia de cada variable es la caída del AUC de prueba al
reentrenar el modelo sin ella (*drop-column importance*).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

FEATURES = ["sexo", "rango_edad", "grupo_educativo", "dpto", "clase"]
FEATURE_LABELS = {
    "sexo": "Sexo",
    "rango_edad": "Rango de edad",
    "grupo_educativo": "Nivel educativo",
    "dpto": "Departamento",
    "clase": "Zona",
}
_EXCLUDED = {"rango_edad": ["0-14"], "grupo_educativo": ["sin_informacion"]}
# Regularización L2 débil: con pocas celdas, la penalización por defecto (C=1) encoge las probabilidades
# hacia la media; el objetivo aquí es estimar proporciones por perfil.
REGULARIZATION_C = 100.0


def _category(value) -> str:
    """Texto estable para una categoría: 1, 1.0 y "1" son la misma (pandas pasa a float las columnas
    enteras con nulos, y un "1.0" frente a un "1" haría que el modelo ignorara la variable)."""
    if isinstance(value, (float, np.floating)) and float(value).is_integer():
        return str(int(value))
    return str(value)


def _categorical(frame: pd.DataFrame) -> pd.DataFrame:
    return frame.apply(lambda column: column.map(_category))


@dataclass(frozen=True)
class TrainingData:
    X: pd.DataFrame
    y: np.ndarray
    weight: np.ndarray

    @property
    def unemployment_rate(self) -> float:
        """TD ponderada del conjunto (la probabilidad "a priori")."""
        return float(np.average(self.y, weights=self.weight)) if self.weight.sum() else float("nan")


def training_rows(cells: pd.DataFrame, features: list[str] = FEATURES) -> TrainingData:
    """Convierte celdas del cubo (con ``w_dsi`` y ``w_oci``) en filas ponderadas desocupado/ocupado."""
    df = cells.dropna(subset=features)
    for column, values in _EXCLUDED.items():
        if column in features:
            df = df[~df[column].isin(values)]
    unemployed = df[df["w_dsi"] > 0]
    employed = df[df["w_oci"] > 0]
    X = _categorical(pd.concat([unemployed[features], employed[features]], ignore_index=True))
    y = np.concatenate([np.ones(len(unemployed)), np.zeros(len(employed))])
    weight = np.concatenate([unemployed["w_dsi"].to_numpy(float), employed["w_oci"].to_numpy(float)])
    return TrainingData(X=X, y=y, weight=weight)


class UnemploymentRiskModel:
    """Regresión logística sobre variables categóricas codificadas *one-hot*."""

    def __init__(self, features: list[str] = FEATURES) -> None:
        self.features = list(features)

    def fit(self, data: TrainingData) -> "UnemploymentRiskModel":
        from sklearn.linear_model import LogisticRegression
        from sklearn.pipeline import make_pipeline
        from sklearn.preprocessing import OneHotEncoder

        if len(np.unique(data.y)) < 2:
            raise ValueError("se necesitan ocupados y desocupados para entrenar el modelo")
        weight = data.weight / data.weight.mean()  # los factores de expansión son del orden de miles
        self._pipeline = make_pipeline(OneHotEncoder(handle_unknown="ignore"), LogisticRegression(C=REGULARIZATION_C, max_iter=5000))
        self._pipeline.fit(data.X[self.features], data.y, logisticregression__sample_weight=weight)
        return self

    def predict_proba(self, X: pd.DataFrame) -> np.ndarray:
        return self._pipeline.predict_proba(_categorical(X[self.features]))[:, 1]

    def probability(self, profile: dict) -> float:
        """Probabilidad de desempleo de un perfil ``{variable: valor}``."""
        row = pd.DataFrame([{f: _category(profile[f]) for f in self.features}])
        return float(self.predict_proba(row)[0])

    def auc(self, data: TrainingData) -> float:
        from sklearn.metrics import roc_auc_score

        return float(roc_auc_score(data.y, self.predict_proba(data.X), sample_weight=data.weight))


def drop_column_importance(train: TrainingData, test: TrainingData,
                           features: list[str] = FEATURES) -> pd.DataFrame:
    """Caída del AUC de prueba al quitar cada variable (mayor = más importante)."""
    full_auc = UnemploymentRiskModel(features).fit(train).auc(test)
    rows = []
    for feature in features:
        rest = [f for f in features if f != feature]
        auc = UnemploymentRiskModel(rest).fit(train).auc(test)
        rows.append({"variable": feature, "nombre": FEATURE_LABELS.get(feature, feature),
                     "importancia": full_auc - auc})
    return pd.DataFrame(rows).sort_values("importancia", ascending=False).reset_index(drop=True)


@dataclass(frozen=True)
class RiskModelResult:
    model: UnemploymentRiskModel
    auc: float
    importance: pd.DataFrame
    td_entrenamiento: float
    periodos_entrenamiento: tuple[int, int]
    periodos_prueba: tuple[int, int]


def train_risk_model(train_cells: pd.DataFrame, test_cells: pd.DataFrame,
                     train_periods: tuple[int, int], test_periods: tuple[int, int]) -> RiskModelResult:
    train, test = training_rows(train_cells), training_rows(test_cells)
    model = UnemploymentRiskModel().fit(train)
    return RiskModelResult(
        model=model,
        auc=model.auc(test),
        importance=drop_column_importance(train, test),
        td_entrenamiento=train.unemployment_rate * 100,
        periodos_entrenamiento=train_periods,
        periodos_prueba=test_periods,
    )
