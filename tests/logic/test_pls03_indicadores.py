"""PLS-03 – Cálculo de los indicadores del mercado laboral (prueba semántica).

Rutinas: geih_bi/analytics/indicators.py::_ratio, indicators_from_sums (HU 10, HU 11).
Fórmulas DANE: TD = DSI/FT, TO = OCI/PET, TGP = FT/PET (× 100).
"""
import math

import pytest

from geih_bi.analytics.indicators import indicators_from_sums

MES = {"w_pet": 1000.0, "w_ft": 600.0, "w_oci": 540.0, "w_dsi": 60.0, "w_fft": 400.0}


def test_PLS_03_C01_valores_calculados_a_mano():
    ind = indicators_from_sums(MES)
    assert ind.td == pytest.approx(10.0)    # 60 / 600
    assert ind.to == pytest.approx(54.0)    # 540 / 1000
    assert ind.tgp == pytest.approx(60.0)   # 600 / 1000
    assert (ind.poblacion_pet, ind.fuerza_trabajo, ind.ocupados, ind.desocupados, ind.inactivos) == (
        1000.0, 600.0, 540.0, 60.0, 400.0)


def test_PLS_03_C02_invariante_ocupados_mas_desocupados_es_la_fuerza_de_trabajo():
    ind = indicators_from_sums(MES)
    assert ind.td + ind.ocupados / ind.fuerza_trabajo * 100 == pytest.approx(100.0)
    assert ind.tgp == pytest.approx(ind.to + ind.desocupados / ind.poblacion_pet * 100)


def test_PLS_03_C03_varios_meses_promedian_poblaciones_y_conservan_tasas():
    tres_meses = {k: v * 3 for k, v in MES.items()}
    uno, tres = indicators_from_sums(MES), indicators_from_sums(tres_meses, n_months=3)
    assert tres.ocupados == pytest.approx(uno.ocupados)
    assert tres.poblacion_pet == pytest.approx(uno.poblacion_pet)
    assert (tres.td, tres.to, tres.tgp) == pytest.approx((uno.td, uno.to, uno.tgp))


def test_PLS_03_C04_sin_fuerza_de_trabajo_la_td_no_existe():
    ind = indicators_from_sums({**MES, "w_ft": 0.0, "w_dsi": 0.0, "w_oci": 0.0})
    assert ind.td is None, "TD = 0 % afirmaría pleno empleo; sin fuerza de trabajo la tasa no existe"


def test_PLS_03_C05_sin_pet_to_y_tgp_no_existen():
    ind = indicators_from_sums({**MES, "w_pet": 0.0})
    assert ind.to is None and ind.tgp is None


@pytest.mark.parametrize("n", [0, -1])
def test_PLS_03_C06_numero_de_meses_invalido(n):
    with pytest.raises(ValueError):
        indicators_from_sums(MES, n_months=n)


def test_PLS_03_C07_claves_faltantes_se_tratan_como_cero():
    ind = indicators_from_sums({})
    assert ind.poblacion_pet == ind.ocupados == 0.0
    assert ind.td is None and ind.to is None and ind.tgp is None


@pytest.mark.xfail(strict=True, reason="D-03-1: _ratio usa 'if den' y NaN es verdadero en Python")
def test_PLS_03_C08_denominador_nan_no_produce_tasa():
    ind = indicators_from_sums({**MES, "w_ft": math.nan})
    assert ind.td is None, f"se esperaba None y se obtuvo {ind.td}"
