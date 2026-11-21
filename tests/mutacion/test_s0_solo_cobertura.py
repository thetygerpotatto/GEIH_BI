"""Suite S0 "solo cobertura" (trabajo de investigación: pruebas de mutación).

Ejecuta TODAS las líneas y ramas de validate.py, indicators.py y filters.py
pero NO contiene ninguna aserción sobre los resultados. Sirve como control
experimental: alcanza ~100 % de cobertura y mide cuántos mutantes se detectan
sin oráculo (solo mueren los que provocan excepciones).

No forma parte de la suite normal del proyecto; se ejecuta explícitamente
con `pytest tests/mutacion/test_s0_solo_cobertura.py`.
"""
import pandas as pd

from geih_bi.analytics.indicators import add_rates, compute_indicators, indicators_from_sums
from geih_bi.etl.validate import validate_month
from geih_bi.models.filters import DashboardFilters, FilterQueryBuilder


def _frame(**overrides):
    data = {"periodo": [202501, 202501], "dpto": ["76", "11"],
            "pet": [1, 1], "ft": [1, 1], "oci": [1, 0], "dsi": [0, 1]}
    data.update(overrides)
    return pd.DataFrame(data)


def _personas():
    return pd.DataFrame({
        "anio": [2025] * 3, "mes": [1] * 3, "fex": [300.0, 100.0, 600.0],
        "pet": [1, 1, 1], "ft": [1, 1, 0], "oci": [1, 0, 0], "dsi": [0, 1, 0], "fft": [0, 0, 1],
    })


def test_s0_validate_todas_las_ramas():
    validate_month(_frame(), td=10.0)
    validate_month(_frame(periodo=[202501, 202502], ft=[1, 0], pet=[0, 1], dpto=["76", None]), td=None)
    validate_month(_frame(), td=55.0)


def test_s0_indicators_todas_las_ramas():
    indicators_from_sums({"w_pet": 1000, "w_ft": 600, "w_oci": 540, "w_dsi": 60, "w_fft": 400}, n_months=2)
    indicators_from_sums({})
    try:
        indicators_from_sums({}, n_months=0)
    except ValueError:
        pass
    compute_indicators(_personas()).as_dict()
    add_rates(pd.DataFrame({"w_pet": [1000.0, 0.0], "w_ft": [600.0, 0.0], "w_oci": [540.0, 0.0],
                            "w_dsi": [60.0, 0.0]}))


def test_s0_filters_todas_las_ramas():
    f = DashboardFilters(anios=(2025,), meses=(1, 2), dptos=("76",), clases=(1,), sexos=(2,),
                         rangos_edad=("15-28",), grupos_educativos=("universitaria",))
    FilterQueryBuilder.from_filters(f)
    FilterQueryBuilder.from_filters(DashboardFilters(anios=()))
    f.previous_year()
    DashboardFilters(anios=(2024, 2025)).previous_year()
    f.without_time()
