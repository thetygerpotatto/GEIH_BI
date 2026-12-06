"""HU 26, 27, 29: modelos de pronóstico, validación walk-forward y escenarios."""
import numpy as np
import pandas as pd
import pytest

from geih_bi.analytics import forecasting as fc


def synthetic_series(n: int = 48, seed: int = 0) -> pd.Series:
    """TD con tendencia a la baja y estacionalidad anual (como la real), más ruido pequeño."""
    t = np.arange(n)
    rng = np.random.default_rng(seed)
    values = 12 - 0.06 * t + 1.5 * np.cos(2 * np.pi * t / 12) + rng.normal(0, 0.1, n)
    return pd.Series(values, index=pd.date_range("2022-01-01", periods=n, freq="MS"))


@pytest.fixture(scope="module")
def y():
    return synthetic_series()


def test_seasonal_naive_repeats_last_year(y):
    pred = fc.SeasonalNaive().fit(y).predict(14).mean
    np.testing.assert_allclose(pred[:12], y.to_numpy()[-12:])
    assert pred[12] == pred[0]


@pytest.mark.parametrize("model", [fc.SeasonalNaive, fc.Sarima, fc.GradientBoosting])
def test_models_reject_short_history(model):
    with pytest.raises(ValueError, match="al menos"):
        model().fit(synthetic_series(11))


def test_sarima_gives_increasing_interval(y):
    pred = fc.Sarima().fit(y).predict(6)
    width = pred.upper - pred.lower
    assert (pred.lower < pred.mean).all() and (pred.mean < pred.upper).all()
    assert width[-1] > width[0]


def test_gradient_boosting_is_deterministic_and_follows_season(y):
    a = fc.GradientBoosting().fit(y).predict(6).mean
    b = fc.GradientBoosting().fit(y).predict(6).mean
    np.testing.assert_array_equal(a, b)
    assert a[0] > a[5]  # enero (pico) por encima de junio, como en la serie


def test_error_metrics():
    m = fc.error_metrics([10, 10, 10], [11, 9, 13])
    assert m["mae"] == pytest.approx(5 / 3)
    assert m["rmse"] == pytest.approx(np.sqrt(11 / 3))
    assert m["mape"] == pytest.approx(50 / 3)


class _Spy(fc.ForecastModel):
    """Registra con cuántos meses se entrena: sirve para comprobar que no hay fuga de datos."""

    seen: list[pd.Timestamp] = []

    def fit(self, y):
        _Spy.seen.append(y.index[-1])
        self._last = float(y.iloc[-1])
        return self

    def predict(self, steps):
        return fc.Prediction(mean=np.full(steps, self._last))


def test_walk_forward_trains_only_on_the_past(y):
    _Spy.seen = []
    pred = fc.walk_forward(_Spy, y, test_size=12)
    assert list(pred.index) == list(y.index[-12:])
    # para predecir el mes i el último dato de entrenamiento es el mes i-1
    assert _Spy.seen == list(y.index[-13:-1])
    np.testing.assert_allclose(pred.to_numpy(), y.to_numpy()[-13:-1])


def test_walk_forward_validates_test_size(y):
    with pytest.raises(ValueError):
        fc.walk_forward(_Spy, y, test_size=0)
    with pytest.raises(ValueError):
        fc.walk_forward(_Spy, y, test_size=len(y))


def test_evaluate_models_ranks_by_mae_and_compares_with_baseline(y):
    ev = fc.evaluate_models(y)
    assert list(ev.metrics.columns) == ["modelo", "mae", "rmse", "mape"]
    assert ev.metrics["mae"].is_monotonic_increasing
    assert ev.best == ev.metrics.loc[0, "modelo"]
    assert set(ev.predictions.columns) == {"fecha", "real", *fc.MODELS}
    # la línea base ignora la tendencia a la baja: un modelo con tendencia debe superarla
    assert ev.beats_baseline and ev.best != fc.BASELINE


def test_baseline_cannot_beat_itself(y):
    ev = fc.evaluate_models(y, models={fc.BASELINE: fc.SeasonalNaive})
    assert ev.best == fc.BASELINE and not ev.beats_baseline


def test_forecast_uses_validation_rmse_when_model_has_no_interval(y):
    out = fc.forecast(fc.SeasonalNaive, y, steps=4, one_step_rmse=0.5)
    assert out["fecha"].tolist() == list(pd.date_range("2026-01-01", periods=4, freq="MS"))
    half_width = (out["superior"] - out["td"]).to_numpy()
    np.testing.assert_allclose(half_width, fc.Z95 * 0.5 * np.sqrt([1, 2, 3, 4]))
    with pytest.raises(ValueError, match="one_step_rmse"):
        fc.forecast(fc.SeasonalNaive, y, steps=4)


def _forecast_df(values, start="2026-01-01"):
    values = np.asarray(values, dtype=float)
    return pd.DataFrame({"fecha": pd.date_range(start, periods=len(values), freq="MS"),
                         "td": values, "inferior": values - 1, "superior": values + 1})


@pytest.mark.parametrize("shift, trend, word", [(-0.5, "disminucion", "disminuya"), (0.5, "aumento", "aumente"),
                                                (0.05, "estable", "estable")])
def test_executive_summary_compares_with_same_months_last_year(y, shift, trend, word):
    last_year = y.loc["2025-01-01":"2025-06-01"].to_numpy()
    summary = fc.executive_summary(y, _forecast_df(last_year + shift), "SARIMA")
    assert summary.tendencia == trend
    assert summary.cambio_interanual == pytest.approx(shift)
    assert word in summary.texto
    assert summary.escenarios["optimista"].lt(summary.escenarios["pesimista"]).all()
    assert summary.td_actual == y.iloc[-1]
