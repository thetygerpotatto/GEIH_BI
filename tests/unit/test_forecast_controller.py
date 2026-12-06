"""HU 26–29: controlador de pronóstico y clasificador sobre un cubo sintético de 48 meses."""
import numpy as np
import pytest

from geih_bi.controllers.forecast import ForecastController, InsufficientData, age_range
from geih_bi.models.repositories import CubeRepository
from tests.conftest import cube_doc


def months(n=48, start=2022):
    return [(start + i // 12) * 100 + i % 12 + 1 for i in range(n)]


def seed_series(db, n=48):
    """TD nacional con tendencia y estacionalidad; las mujeres con más desempleo que los hombres."""
    docs = []
    for t, periodo in enumerate(months(n)):
        td = 12 - 0.06 * t + 1.5 * np.cos(2 * np.pi * t / 12)
        for sexo, factor in ((1, 0.8), (2, 1.2)):
            dsi = 6.0 * td * factor
            docs.append(cube_doc(periodo, sexo=sexo, ft=600.0, dsi=dsi, oci=600.0 - dsi))
    db["cubo_mensual"].insert_many(docs)


@pytest.fixture
def controller(mongo_db):
    seed_series(mongo_db)
    return ForecastController(CubeRepository(mongo_db))


def test_national_series(controller):
    y = controller.national_series()
    assert len(y) == 48 and str(y.index[0].date()) == "2022-01-01"
    assert y.iloc[0] == pytest.approx(13.5)


def test_forecast_of_best_model(controller):
    result = controller.forecast()
    assert result.modelo == result.evaluacion.best
    assert len(result.pronostico) == 6
    assert str(result.proximo_mes["fecha"].date()) == "2026-01-01"
    assert (result.pronostico["inferior"] <= result.pronostico["td"]).all()


def test_results_are_cached_until_periods_change(controller, mongo_db):
    first = controller.evaluation()
    assert controller.evaluation() is first
    mongo_db["cubo_mensual"].insert_one(cube_doc(202601, ft=600.0, dsi=60.0, oci=540.0))
    assert controller.evaluation() is not first


def test_executive_summary(controller):
    summary = controller.executive_summary()
    assert summary.tendencia == "disminucion"  # la serie sintética baja 0,72 p.p. por año
    assert len(summary.escenarios) == 6
    assert (summary.escenarios["optimista"] <= summary.escenarios["pesimista"]).all()


def test_insufficient_data(seeded_db):
    controller = ForecastController(CubeRepository(seeded_db))
    with pytest.raises(InsufficientData, match="al menos"):
        controller.forecast()
    with pytest.raises(InsufficientData):
        controller.risk_model()


def test_missing_months_are_rejected(mongo_db):
    seed_series(mongo_db)
    mongo_db["cubo_mensual"].delete_many({"periodo": 202306})
    with pytest.raises(InsufficientData, match="faltantes"):
        ForecastController(CubeRepository(mongo_db)).evaluation()


def test_risk_model_uses_temporal_split(controller):
    result = controller.risk_model()
    assert result.periodos_entrenamiento == (202201, 202412)
    assert result.periodos_prueba == (202501, 202512)
    assert result.importance.loc[0, "variable"] == "sexo"  # la única variable que cambia el desempleo


def test_unemployment_probability_by_profile(controller):
    profile = dict(edad=30, grupo_educativo="media", dpto="76", clase=1)
    woman = controller.unemployment_probability(sexo=2, **profile)
    man = controller.unemployment_probability(sexo=1, **profile)
    assert woman > man
    assert woman / man == pytest.approx(1.2 / 0.8, rel=0.05)


def test_minimum_working_age(controller):
    with pytest.raises(ValueError, match="15"):
        controller.unemployment_probability(sexo=1, edad=14, grupo_educativo="media", dpto="76", clase=1)


@pytest.mark.parametrize("edad, label", [(15, "15-28"), (28, "15-28"), (29, "29-44"), (60, "60+"), (99, "60+")])
def test_age_range(edad, label):
    assert age_range(edad) == label
