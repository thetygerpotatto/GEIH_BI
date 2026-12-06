"""HU 12–14 y 25: medias ponderadas, mediana y cuartiles ponderados, diagrama de cajas."""
import numpy as np
import pandas as pd
import pytest

from geih_bi.analytics.descriptive import (
    box_stats,
    box_stats_by_group,
    employment_metrics,
    weighted_median,
    weighted_quantiles,
)


def test_employment_metrics_from_cube_sums():
    m = employment_metrics({"w_ingreso": 3_000.0, "w_ingreso_n": 2.0, "w_horas": 90.0, "w_horas_n": 2.0,
                            "w_semanas": 30.0, "w_semanas_n": 3.0, "w_informal": 1.0, "w_informal_n": 4.0})
    assert (m.ingreso_promedio, m.horas_promedio, m.semanas_buscando, m.informalidad) == (1500, 45, 10, 25)


def test_employment_metrics_without_denominators_are_none():
    m = employment_metrics({})
    assert m == type(m)(None, None, None, None)


def test_weighted_median_respects_weights():
    # el valor 100 pesa más que todos los demás juntos
    assert weighted_median([1, 2, 3, 100], [1, 1, 1, 10]) == 100
    assert weighted_median([5, 1, 3], [1, 1, 1]) == 3


def test_equal_weights_match_numpy_inverted_cdf():
    rng = np.random.default_rng(0)
    values = rng.integers(0, 1000, 101)
    expected = np.quantile(values, [0.25, 0.5, 0.75], method="inverted_cdf")
    np.testing.assert_array_equal(weighted_quantiles(values, np.ones(101), [0.25, 0.5, 0.75]), expected)


def test_weighted_quantiles_empty_or_zero_weight():
    assert np.isnan(weighted_quantiles([], [], [0.5])).all()
    assert weighted_median([1, 2], [0, 0]) is None


def test_box_stats_whiskers_exclude_outliers_but_mean_does_not():
    values = [10, 11, 12, 13, 14, 15, 16, 1000]
    stats = box_stats(values, [1] * 8)
    assert stats.bigote_superior == 16  # 1000 queda fuera de 1,5 RIC
    assert stats.mediana == 13
    assert stats.media == pytest.approx(np.mean(values))
    assert stats.n == 8


def test_box_stats_none_without_data():
    assert box_stats([], []) is None


def test_box_stats_by_group_follows_order_and_skips_missing_groups():
    df = pd.DataFrame({"g": ["b", "a", "a", "b"], "ingreso_laboral": [1, 2, 4, 3], "fex": [1, 1, 1, 1]})
    out = box_stats_by_group(df, "g", order=["a", "c", "b"])
    assert out["g"].tolist() == ["a", "b"]
    assert out.loc[0, "mediana"] == 2
