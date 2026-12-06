"""Pronóstico de la tasa de desempleo mensual (HU 26, 27, 29).

Tres modelos con la misma interfaz (``fit`` sobre la historia, ``predict`` de ``steps`` meses):

* **Línea base estacional**: el valor del mismo mes del año anterior (``y[t-12]``).
* **SARIMA(1,0,0)(0,1,1)12**: autorregresivo con diferencia estacional; da su propio intervalo.
* **Gradient Boosting**: árboles sobre los rezagos 1, 2, 3 y 12 y el mes del año; pronóstico recursivo.

La evaluación es *walk-forward*: para cada uno de los últimos ``test_size`` meses el modelo se reentrena
solo con los meses anteriores y predice el siguiente, así que nunca ve el dato que pronostica.
"""
from __future__ import annotations

import math
import warnings
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Callable

import numpy as np
import pandas as pd

SEASON = 12
Z95 = 1.959963984540054
TEST_SIZE = 12
HORIZON = 6


@dataclass(frozen=True)
class Prediction:
    mean: np.ndarray
    lower: np.ndarray | None = None  # límites del 95 % si el modelo los estima
    upper: np.ndarray | None = None


class ForecastModel(ABC):
    name: str = ""

    @abstractmethod
    def fit(self, y: pd.Series) -> "ForecastModel":
        """``y``: serie mensual con índice de fechas (inicio de mes) consecutivas."""

    @abstractmethod
    def predict(self, steps: int) -> Prediction: ...


def _require(y: pd.Series, minimum: int, name: str) -> None:
    if len(y) < minimum:
        raise ValueError(f"{name} necesita al menos {minimum} meses de historia (hay {len(y)})")


class SeasonalNaive(ForecastModel):
    name = "Línea base estacional"

    def fit(self, y: pd.Series) -> "SeasonalNaive":
        _require(y, SEASON, self.name)
        self._last_season = y.to_numpy(dtype=float)[-SEASON:]
        return self

    def predict(self, steps: int) -> Prediction:
        return Prediction(mean=np.array([self._last_season[i % SEASON] for i in range(steps)]))


class Sarima(ForecastModel):
    name = "SARIMA"
    order = (1, 0, 0)
    seasonal_order = (0, 1, 1, SEASON)

    def fit(self, y: pd.Series) -> "Sarima":
        from statsmodels.tsa.statespace.sarimax import SARIMAX

        _require(y, 2 * SEASON + 1, self.name)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # avisos de convergencia con series cortas
            model = SARIMAX(y.to_numpy(dtype=float), order=self.order, seasonal_order=self.seasonal_order)
            self._result = model.fit(disp=False)
        return self

    def predict(self, steps: int) -> Prediction:
        forecast = self._result.get_forecast(steps)
        interval = np.asarray(forecast.conf_int(alpha=0.05))
        return Prediction(mean=np.asarray(forecast.predicted_mean), lower=interval[:, 0], upper=interval[:, 1])


class GradientBoosting(ForecastModel):
    name = "Gradient Boosting"
    lags = (1, 2, 3, SEASON)

    def _features(self, history: list[float], month: int) -> list[float]:
        return [history[-lag] for lag in self.lags] + [month]

    def fit(self, y: pd.Series) -> "GradientBoosting":
        from sklearn.ensemble import GradientBoostingRegressor

        max_lag = max(self.lags)
        _require(y, max_lag + SEASON, self.name)
        values = y.to_numpy(dtype=float).tolist()
        months = list(y.index.month)
        X = [self._features(values[:t], months[t]) for t in range(max_lag, len(values))]
        target = values[max_lag:]
        self._model = GradientBoostingRegressor(
            n_estimators=300, learning_rate=0.05, max_depth=2, subsample=0.8, random_state=0
        ).fit(X, target)
        self._history = values
        self._next_month = y.index[-1].month % 12 + 1
        return self

    def predict(self, steps: int) -> Prediction:
        history = list(self._history)
        month = self._next_month
        out = []
        for _ in range(steps):
            value = float(self._model.predict([self._features(history, month)])[0])
            out.append(value)
            history.append(value)
            month = month % 12 + 1
        return Prediction(mean=np.array(out))


ModelFactory = Callable[[], ForecastModel]
MODELS: dict[str, ModelFactory] = {
    SeasonalNaive.name: SeasonalNaive,
    Sarima.name: Sarima,
    GradientBoosting.name: GradientBoosting,
}
BASELINE = SeasonalNaive.name


# ------------------------------------------------------------------ evaluación
def error_metrics(actual, predicted) -> dict[str, float]:
    """MAE y RMSE en puntos porcentuales; MAPE en % del valor real."""
    actual = np.asarray(actual, dtype=float)
    predicted = np.asarray(predicted, dtype=float)
    errors = predicted - actual
    return {
        "mae": float(np.mean(np.abs(errors))),
        "rmse": float(np.sqrt(np.mean(errors ** 2))),
        "mape": float(np.mean(np.abs(errors / actual)) * 100),
    }


def walk_forward(factory: ModelFactory, y: pd.Series, test_size: int = TEST_SIZE) -> pd.Series:
    """Predicción a un paso de cada uno de los últimos ``test_size`` meses, reentrenando cada vez."""
    if test_size < 1 or test_size >= len(y):
        raise ValueError("test_size debe estar entre 1 y la longitud de la serie - 1")
    start = len(y) - test_size
    predictions = [float(factory().fit(y.iloc[:i]).predict(1).mean[0]) for i in range(start, len(y))]
    return pd.Series(predictions, index=y.index[start:], name="prediccion")


@dataclass(frozen=True)
class Evaluation:
    metrics: pd.DataFrame        # modelo, mae, rmse, mape (ordenado de mejor a peor)
    predictions: pd.DataFrame    # fecha, real y una columna por modelo
    best: str
    beats_baseline: bool

    def rmse(self, model: str) -> float:
        return float(self.metrics.set_index("modelo").loc[model, "rmse"])


def evaluate_models(y: pd.Series, models: dict[str, ModelFactory] | None = None,
                    test_size: int = TEST_SIZE, baseline: str = BASELINE) -> Evaluation:
    models = models or MODELS
    predictions = pd.DataFrame({"fecha": y.index[-test_size:], "real": y.to_numpy()[-test_size:]})
    rows = []
    for name, factory in models.items():
        pred = walk_forward(factory, y, test_size)
        predictions[name] = pred.to_numpy()
        rows.append({"modelo": name, **error_metrics(predictions["real"], pred)})
    metrics = pd.DataFrame(rows).sort_values(["mae", "rmse"], kind="stable").reset_index(drop=True)
    best = str(metrics.loc[0, "modelo"])
    by_model = metrics.set_index("modelo")
    beats = baseline in by_model.index and best != baseline and by_model.loc[best, "mae"] < by_model.loc[baseline, "mae"]
    return Evaluation(metrics=metrics, predictions=predictions, best=best, beats_baseline=bool(beats))


# ------------------------------------------------------------------ pronóstico
def forecast(factory: ModelFactory, y: pd.Series, steps: int = HORIZON,
             one_step_rmse: float | None = None) -> pd.DataFrame:
    """Pronóstico con banda del 95 %.

    Si el modelo no estima su propio intervalo, se usa el error de la validación walk-forward
    (``one_step_rmse``) creciendo con la raíz del horizonte: ``±1,96·RMSE·√h``.
    """
    prediction = factory().fit(y).predict(steps)
    lower, upper = prediction.lower, prediction.upper
    if lower is None or upper is None:
        if one_step_rmse is None:
            raise ValueError("el modelo no da intervalo: indique one_step_rmse")
        spread = Z95 * one_step_rmse * np.sqrt(np.arange(1, steps + 1))
        lower, upper = prediction.mean - spread, prediction.mean + spread
    dates = pd.date_range(y.index[-1] + pd.offsets.MonthBegin(1), periods=steps, freq="MS")
    return pd.DataFrame({"fecha": dates, "td": prediction.mean, "inferior": lower, "superior": upper})


@dataclass(frozen=True)
class ExecutiveSummary:
    """Escenarios para el gerente (HU 29)."""

    modelo: str
    escenarios: pd.DataFrame     # fecha, base, optimista, pesimista
    td_actual: float             # último mes observado
    fecha_actual: pd.Timestamp
    cambio_interanual: float     # pronóstico medio − mismos meses del año anterior, en p.p.
    tendencia: str               # "aumento" | "disminucion" | "estable"

    @property
    def texto(self) -> str:
        meses = len(self.escenarios)
        cambio = abs(self.cambio_interanual)
        cifra = f"{cambio:.1f}".replace(".", ",")
        if self.tendencia == "estable":
            return (f"Se espera que el desempleo se mantenga estable en los próximos {meses} meses "
                    "frente a los mismos meses del año anterior.")
        verbo = "aumente" if self.tendencia == "aumento" else "disminuya"
        return (f"Se espera que el desempleo {verbo} en promedio {cifra} puntos porcentuales en los "
                f"próximos {meses} meses frente a los mismos meses del año anterior.")


STABLE_THRESHOLD = 0.1  # p.p.


def executive_summary(y: pd.Series, forecast_df: pd.DataFrame, model: str) -> ExecutiveSummary:
    """Base = pronóstico; optimista = límite inferior; pesimista = límite superior del intervalo."""
    a_year_before = forecast_df["fecha"] - pd.DateOffset(years=1)
    previous = y.reindex(pd.DatetimeIndex(a_year_before))
    change = float(np.nanmean(forecast_df["td"].to_numpy() - previous.to_numpy()))
    if math.isnan(change) or abs(change) < STABLE_THRESHOLD:
        trend = "estable"
    else:
        trend = "aumento" if change > 0 else "disminucion"
    scenarios = pd.DataFrame({
        "fecha": forecast_df["fecha"],
        "base": forecast_df["td"],
        "optimista": forecast_df["inferior"],
        "pesimista": forecast_df["superior"],
    })
    return ExecutiveSummary(
        modelo=model, escenarios=scenarios, td_actual=float(y.iloc[-1]), fecha_actual=y.index[-1],
        cambio_interanual=0.0 if math.isnan(change) else change, tendencia=trend,
    )
