"""Suite S2 — pruebas dirigidas por mutantes sobrevivientes de analytics/indicators.py.

Cada prueba indica el ID del caso (MUT-IND-xx) y los mutantes de mutmut que mata.
Técnicas: oráculo exacto sobre TODAS las salidas (no solo td), partición de
equivalencia en banderas 0/1, número de meses (0, 1, varios) y valores límite
en los denominadores de add_rates.
"""
import math

import pandas as pd
import pytest

from geih_bi.analytics.indicators import (
    LaborIndicators,
    add_rates,
    compute_indicators,
    indicators_from_sums,
    weighted_sums,
)


def _personas(meses=(1,)):
    """4 personas por mes: ocupado, desocupado, inactivo y menor fuera de la PET."""
    filas = []
    for mes in meses:
        filas += [
            {"anio": 2025, "mes": mes, "fex": 300.0, "pet": 1, "ft": 1, "oci": 1, "dsi": 0, "fft": 0},
            {"anio": 2025, "mes": mes, "fex": 100.0, "pet": 1, "ft": 1, "oci": 0, "dsi": 1, "fft": 0},
            {"anio": 2025, "mes": mes, "fex": 600.0, "pet": 1, "ft": 0, "oci": 0, "dsi": 0, "fft": 1},
            {"anio": 2025, "mes": mes, "fex": 50.0, "pet": 0, "ft": 0, "oci": 0, "dsi": 0, "fft": 0},
        ]
    return pd.DataFrame(filas)


ESPERADO_UN_MES = {"w_pet": 1000.0, "w_ft": 400.0, "w_oci": 300.0, "w_dsi": 100.0, "w_fft": 600.0}


# MUT-IND-01 — mata weighted_sums__8, 22, 36 (`fex * flag` -> `fex / flag`: x/0 = inf)
#              y __19, 20, 33, 34 (claves w_oci / w_fft renombradas)
def test_mut_ind_weighted_sums_todas_las_claves_exactas():
    assert weighted_sums(_personas()) == pytest.approx(ESPERADO_UN_MES)
    assert set(weighted_sums(_personas())) == set(ESPERADO_UN_MES)


# MUT-IND-02 — mata indicators_from_sums__4, 5, 6 (mensaje del ValueError alterado)
@pytest.mark.parametrize("n", [0, -1])
def test_mut_ind_mensaje_exacto_n_months_invalido(n):
    with pytest.raises(ValueError, match=r"^n_months debe ser >= 1$"):
        indicators_from_sums(ESPERADO_UN_MES, n_months=n)


# MUT-IND-03 — mata indicators_from_sums__30, 32, 33 (`/ n_months` -> `* n_months`)
def test_mut_ind_todas_las_poblaciones_se_promedian():
    sums = {k: v * 2 for k, v in ESPERADO_UN_MES.items()}
    ind = indicators_from_sums(sums, n_months=2)
    assert ind == LaborIndicators(
        poblacion_pet=1000.0, fuerza_trabajo=400.0, ocupados=300.0, desocupados=100.0, inactivos=600.0,
        td=pytest.approx(25.0), to=pytest.approx(30.0), tgp=pytest.approx(40.0),
    )


# MUT-IND-04 — mata compute_indicators__8 (shape[0] -> shape[1]) con un solo mes
def test_mut_ind_compute_un_mes_no_divide_poblaciones():
    ind = compute_indicators(_personas())
    assert (ind.poblacion_pet, ind.fuerza_trabajo, ind.ocupados, ind.desocupados, ind.inactivos) == (
        1000.0, 400.0, 300.0, 100.0, 600.0)
    assert (ind.td, ind.to, ind.tgp) == (pytest.approx(25.0), pytest.approx(30.0), pytest.approx(40.0))


# MUT-IND-05 — mata compute_indicators__13 (se omite n_months) y __8 con tres meses
def test_mut_ind_compute_varios_meses_promedia_poblaciones():
    ind = compute_indicators(_personas(meses=(1, 2, 3)))
    assert ind.poblacion_pet == pytest.approx(1000.0)
    assert ind.inactivos == pytest.approx(600.0)
    assert ind.td == pytest.approx(25.0)


# MUT-IND-06 — mata compute_indicators__2 (`or 1` -> `and 1`: 0 meses -> ValueError)
def test_mut_ind_compute_dataframe_vacio_no_falla():
    ind = compute_indicators(_personas().iloc[0:0])
    assert ind.poblacion_pet == 0.0
    assert ind.td is None and ind.to is None and ind.tgp is None


# MUT-IND-07 — mata add_rates__26, 29, 30, 33 (columna `to`) y 34, 37, 38, 41 (columna `tgp`)
def test_mut_ind_add_rates_calcula_td_to_tgp():
    grupos = pd.DataFrame({"w_pet": [1000.0], "w_ft": [400.0], "w_oci": [300.0], "w_dsi": [100.0]})
    out = add_rates(grupos)
    assert out.loc[0, ["td", "to", "tgp"]].tolist() == pytest.approx([25.0, 30.0, 40.0])


# MUT-IND-08 — mata add_rates__9 y __17 (`> 0` -> `> 1`): denominador en (0, 1]
def test_mut_ind_add_rates_denominador_pequeno_positivo():
    out = add_rates(pd.DataFrame({"w_pet": [1.0], "w_ft": [0.5], "w_oci": [0.25], "w_dsi": [0.25]}))
    assert out.loc[0, ["td", "to", "tgp"]].tolist() == pytest.approx([50.0, 25.0, 50.0])


# MUT-IND-09 — add_rates con denominador cero produce NaN, nunca inf (valor límite)
def test_mut_ind_add_rates_denominador_cero_es_nan():
    out = add_rates(pd.DataFrame({"w_pet": [0.0], "w_ft": [0.0], "w_oci": [0.0], "w_dsi": [0.0]}))
    assert all(math.isnan(v) for v in out.loc[0, ["td", "to", "tgp"]])


# MUT-IND-10 — add_rates no modifica el DataFrame de entrada
def test_mut_ind_add_rates_no_muta_la_entrada():
    grupos = pd.DataFrame({"w_pet": [1000.0], "w_ft": [400.0], "w_oci": [300.0], "w_dsi": [100.0]})
    add_rates(grupos)
    assert list(grupos.columns) == ["w_pet", "w_ft", "w_oci", "w_dsi"]


# MUT-IND-11 — mata LaborIndicators.as_dict__1 (sin pruebas en S1)
def test_mut_ind_as_dict():
    ind = indicators_from_sums(ESPERADO_UN_MES)
    assert ind.as_dict() == {
        "poblacion_pet": 1000.0, "fuerza_trabajo": 400.0, "ocupados": 300.0, "desocupados": 100.0,
        "inactivos": 600.0, "td": pytest.approx(25.0), "to": pytest.approx(30.0), "tgp": pytest.approx(40.0),
    }
