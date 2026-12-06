"""Controlador de la estadística probabilística (HU 26–29).

Los modelos se entrenan con la serie nacional del cubo y se guardan en memoria; se vuelven a entrenar
solo si cambian los periodos cargados (después de una nueva carga ETL).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

import pandas as pd

from geih_bi.analytics import forecasting
from geih_bi.analytics.classifier import FEATURES, RiskModelResult, train_risk_model
from geih_bi.analytics.forecasting import Evaluation, ExecutiveSummary
from geih_bi.analytics.indicators import add_rates
from geih_bi.etl import catalogs
from geih_bi.models.repositories import CubeRepository

MIN_AGE = 15


class InsufficientData(Exception):
    """No hay suficientes meses cargados para entrenar o evaluar los modelos."""


@dataclass(frozen=True)
class ForecastResult:
    historia: pd.Series          # TD nacional observada (índice: inicio de mes)
    pronostico: pd.DataFrame     # fecha, td, inferior, superior
    modelo: str
    evaluacion: Evaluation

    @property
    def proximo_mes(self) -> pd.Series:
        return self.pronostico.iloc[0]

    @property
    def ultimo_mes(self) -> pd.Series:
        return self.pronostico.iloc[-1]


def age_range(edad: int) -> str:
    for desde, hasta, label in catalogs.RANGOS_EDAD:
        if desde <= edad <= hasta:
            return label
    raise ValueError(f"edad fuera de rango: {edad}")


class ForecastController:
    def __init__(self, cube: CubeRepository, test_size: int = forecasting.TEST_SIZE,
                 horizon: int = forecasting.HORIZON) -> None:
        self._cube = cube
        self.test_size = test_size
        self.horizon = horizon
        self._cache: dict[str, tuple[tuple, Any]] = {}

    def _cached(self, name: str, compute: Callable[[], Any]) -> Any:
        key = tuple(self._cube.available_periods())
        hit = self._cache.get(name)
        if hit is None or hit[0] != key:
            self._cache[name] = (key, compute())
        return self._cache[name][1]

    # --------------------------------------------------------------- serie
    def national_series(self) -> pd.Series:
        """TD nacional mensual (sin filtros), con índice de fechas de inicio de mes."""
        df = self._cube.aggregate({}, ["periodo"])
        if df.empty:
            return pd.Series(dtype=float)
        df = add_rates(df).dropna(subset=["td"]).sort_values("periodo")
        index = pd.DatetimeIndex(pd.to_datetime(df["periodo"].astype(int).astype(str), format="%Y%m"), freq=None)
        return pd.Series(df["td"].to_numpy(float), index=index, name="td")

    def _series_for_models(self) -> pd.Series:
        y = self.national_series()
        # SARIMA y Gradient Boosting necesitan dos años antes del primer mes evaluado
        needed = self.test_size + 2 * forecasting.SEASON + 1
        if len(y) < needed:
            raise InsufficientData(f"Se necesitan al menos {needed} meses cargados para los modelos (hay {len(y)}).")
        expected = pd.date_range(y.index[0], periods=len(y), freq="MS")
        if not y.index.equals(expected):
            raise InsufficientData("La serie mensual tiene meses faltantes; complete la carga ETL.")
        return y.asfreq("MS")

    # ---------------------------------------------------------- HU 26, 27
    def evaluation(self) -> Evaluation:
        return self._cached("evaluation", lambda: forecasting.evaluate_models(self._series_for_models(),
                                                                               test_size=self.test_size))

    def forecast(self) -> ForecastResult:
        """Pronóstico del mejor modelo de la evaluación para los próximos ``horizon`` meses."""
        def compute() -> ForecastResult:
            y = self._series_for_models()
            evaluation = self.evaluation()
            model = evaluation.best
            frame = forecasting.forecast(forecasting.MODELS[model], y, self.horizon, evaluation.rmse(model))
            return ForecastResult(historia=y, pronostico=frame, modelo=model, evaluacion=evaluation)

        return self._cached("forecast", compute)

    # --------------------------------------------------------------- HU 29
    def executive_summary(self) -> ExecutiveSummary:
        result = self.forecast()
        return forecasting.executive_summary(result.historia, result.pronostico, result.modelo)

    # --------------------------------------------------------------- HU 28
    def risk_model(self) -> RiskModelResult:
        def compute() -> RiskModelResult:
            periods = self._cube.available_periods()
            if len(periods) <= self.test_size:
                raise InsufficientData(
                    f"Se necesitan más de {self.test_size} meses cargados para entrenar el clasificador.")
            cut = periods[-self.test_size]
            train = self._cube.aggregate({"periodo": {"$lt": cut}}, FEATURES)
            test = self._cube.aggregate({"periodo": {"$gte": cut}}, FEATURES)
            return train_risk_model(train, test, (periods[0], periods[-self.test_size - 1]), (cut, periods[-1]))

        return self._cached("risk_model", compute)

    def unemployment_probability(self, sexo: int, edad: int, grupo_educativo: str, dpto: str, clase: int) -> float:
        """Probabilidad (0–1) de que una persona de la fuerza de trabajo con ese perfil esté desocupada."""
        if edad < MIN_AGE:
            raise ValueError(f"La edad mínima para trabajar es {MIN_AGE} años.")
        profile = {"sexo": sexo, "rango_edad": age_range(edad), "grupo_educativo": grupo_educativo,
                   "dpto": dpto, "clase": clase}
        return self.risk_model().model.probability(profile)
