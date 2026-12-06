"""HU 28: clasificador de riesgo de desempleo entrenado sobre celdas del cubo."""
import pandas as pd
import pytest

from geih_bi.analytics import classifier as cl


def cells(young_td=0.30, adult_td=0.05, ft=1000.0):
    """Celdas donde solo la edad determina el desempleo; el sexo no aporta nada."""
    rows = []
    for sexo in (1, 2):
        for rango, td in (("15-28", young_td), ("29-44", adult_td), ("0-14", 0.9)):
            for dpto in ("11", "76"):
                rows.append({"sexo": sexo, "rango_edad": rango, "grupo_educativo": "media", "dpto": dpto,
                             "clase": 1, "w_dsi": ft * td, "w_oci": ft * (1 - td)})
    rows.append({"sexo": 1, "rango_edad": "29-44", "grupo_educativo": "sin_informacion", "dpto": "11",
                 "clase": 1, "w_dsi": 999.0, "w_oci": 1.0})
    rows.append({"sexo": None, "rango_edad": "29-44", "grupo_educativo": "media", "dpto": "11",
                 "clase": 1, "w_dsi": 999.0, "w_oci": 1.0})
    return pd.DataFrame(rows)


def test_training_rows_split_cells_and_drop_excluded_values():
    data = cl.training_rows(cells())
    assert set(data.X["rango_edad"]) == {"15-28", "29-44"}       # sin menores de 15
    assert "sin_informacion" not in set(data.X["grupo_educativo"])
    assert len(data.X) == 2 * 2 * 2 * 2                           # celdas válidas × {desocupado, ocupado}
    assert data.unemployment_rate == pytest.approx((0.30 + 0.05) / 2)


def test_model_learns_age_effect():
    model = cl.UnemploymentRiskModel().fit(cl.training_rows(cells()))
    profile = {"sexo": 1, "grupo_educativo": "media", "dpto": "11", "clase": 1}
    young = model.probability({**profile, "rango_edad": "15-28"})
    adult = model.probability({**profile, "rango_edad": "29-44"})
    assert young == pytest.approx(0.30, abs=0.02)
    assert adult == pytest.approx(0.05, abs=0.02)


def test_unknown_category_does_not_fail():
    model = cl.UnemploymentRiskModel().fit(cl.training_rows(cells()))
    p = model.probability({"sexo": 1, "rango_edad": "15-28", "grupo_educativo": "media", "dpto": "99", "clase": 1})
    assert 0 < p < 1


def test_auc_and_drop_column_importance_rank_the_informative_variable():
    train, test = cl.training_rows(cells()), cl.training_rows(cells(young_td=0.28, adult_td=0.06))
    model = cl.UnemploymentRiskModel().fit(train)
    assert model.auc(test) > 0.65
    importance = cl.drop_column_importance(train, test)
    assert importance.loc[0, "variable"] == "rango_edad"
    assert importance.set_index("variable").loc["sexo", "importancia"] == pytest.approx(0, abs=1e-6)


def test_fit_requires_both_classes():
    data = cl.training_rows(cells(young_td=0.0, adult_td=0.0))
    with pytest.raises(ValueError, match="ocupados y desocupados"):
        cl.UnemploymentRiskModel().fit(data)


def test_train_risk_model_result():
    result = cl.train_risk_model(cells(), cells(), (202201, 202412), (202501, 202512))
    assert result.auc > 0.7
    assert result.td_entrenamiento == pytest.approx(17.5)
    assert list(result.importance["nombre"])[0] == "Rango de edad"
    assert result.periodos_prueba == (202501, 202512)


def test_float_and_int_categories_are_the_same():
    """Con nulos, pandas convierte sexo a float (1.0); el perfil llega como entero (1)."""
    model = cl.UnemploymentRiskModel().fit(cl.training_rows(cells()))
    base = {"rango_edad": "15-28", "grupo_educativo": "media", "dpto": "11", "clase": 1}
    assert model.probability({**base, "sexo": 1}) == pytest.approx(model.probability({**base, "sexo": 1.0}))
    assert set(cl.training_rows(cells()).X["sexo"]) == {"1", "2"}
