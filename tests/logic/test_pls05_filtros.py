"""PLS-05 – Filtros del tablero y comparación con el año anterior (lógica + semántica).

Rutinas: geih_bi/models/filters.py::FilterQueryBuilder._in, from_filters, DashboardFilters.previous_year;
         geih_bi/controllers/dashboard.py::KpiSummary.variacion, DashboardController.kpis (HU 10, 16–18).
"""
import pytest

from geih_bi.analytics.indicators import indicators_from_sums
from geih_bi.controllers.dashboard import DashboardController, KpiSummary
from geih_bi.models.filters import DashboardFilters, FilterQueryBuilder
from geih_bi.models.repositories import CubeRepository

TODOS = DashboardFilters(anios=())


# ------------------------------------------------------------- _in (V(G) = 3)
def test_PLS_05_C01_sin_filtros_no_restringe():
    assert FilterQueryBuilder.from_filters(TODOS) == {}


def test_PLS_05_C02_un_valor_es_igualdad():
    assert FilterQueryBuilder.from_filters(DashboardFilters(anios=(2025,))) == {"anio": 2025}


def test_PLS_05_C03_varios_valores_es_in():
    assert FilterQueryBuilder.from_filters(DashboardFilters(anios=(2024, 2025))) == {
        "anio": {"$in": [2024, 2025]}}


def test_PLS_05_C04_los_filtros_se_combinan_con_y():
    match = FilterQueryBuilder.from_filters(
        DashboardFilters(anios=(2025,), dptos=("76", "11"), sexos=(2,)))
    assert match == {"anio": 2025, "dpto": {"$in": ["76", "11"]}, "sexo": 2}


def test_PLS_05_C04b_cada_filtro_va_a_su_campo():
    f = DashboardFilters(anios=(2025,), meses=(1,), dptos=("76",), clases=(2,), sexos=(1,),
                         rangos_edad=("15-28",), grupos_educativos=("media",))
    assert FilterQueryBuilder.from_filters(f) == {
        "anio": 2025, "mes": 1, "dpto": "76", "clase": 2, "sexo": 1,
        "rango_edad": "15-28", "grupo_educativo": "media"}


# ------------------------------------------------------ previous_year (V(G) = 2)
def test_PLS_05_C05_anio_anterior_conserva_los_demas_filtros():
    f = DashboardFilters(anios=(2025,), meses=(1, 2), dptos=("76",))
    assert f.previous_year() == DashboardFilters(anios=(2024,), meses=(1, 2), dptos=("76",))


@pytest.mark.parametrize("anios", [(), (2024, 2025)], ids=["ninguno", "dos"])
def test_PLS_05_C06_sin_un_unico_anio_no_hay_comparacion(anios):
    assert DashboardFilters(anios=anios).previous_year() is None


# ---------------------------------------------------------- variacion (V(G) = 3)
ACTUAL = indicators_from_sums({"w_pet": 1000.0, "w_ft": 600.0, "w_oci": 540.0, "w_dsi": 60.0})
ANTERIOR = indicators_from_sums({"w_pet": 1000.0, "w_ft": 600.0, "w_oci": 525.0, "w_dsi": 75.0})
SIN_FT = indicators_from_sums({"w_pet": 1000.0})


def test_PLS_05_C07_sin_anio_anterior_no_hay_variacion():
    assert KpiSummary(ACTUAL, None, muestra=100, meses=1).variacion("td") is None


@pytest.mark.parametrize("actual,anterior", [(SIN_FT, ANTERIOR), (ACTUAL, SIN_FT)],
                         ids=["actual-nula", "anterior-nula"])
def test_PLS_05_C08_tasa_nula_en_algun_anio_no_hay_variacion(actual, anterior):
    assert KpiSummary(actual, anterior, muestra=100, meses=1).variacion("td") is None


def test_PLS_05_C08b_variacion_en_puntos_porcentuales_no_relativa():
    # TD 10 % frente a 12,5 %: −2,5 p.p. (la variación relativa sería −20 %)
    assert KpiSummary(ACTUAL, ANTERIOR, muestra=100, meses=1).variacion("td") == pytest.approx(-2.5)


# ------------------------------------------------- kpis de extremo a extremo
@pytest.fixture
def tablero(seeded_db):
    return DashboardController(CubeRepository(seeded_db))


def test_PLS_05_C09_variacion_anual_con_datos_conocidos(tablero):
    """Valle (76): enero 2025 TD = 120/1200 = 10 %; enero 2024 TD = 150/1200 = 12,5 %."""
    kpi = tablero.kpis(DashboardFilters(anios=(2025,), dptos=("76",)))
    assert kpi.actual.td == pytest.approx(10.0)
    assert kpi.anterior.td == pytest.approx(12.5)
    assert kpi.variacion("td") == pytest.approx(-2.5)


def test_PLS_05_C10_primer_anio_con_datos_no_tiene_variacion(tablero):
    kpi = tablero.kpis(DashboardFilters(anios=(2024,)))
    assert kpi.anterior is None and kpi.variacion("td") is None


def test_PLS_05_C11_filtro_sin_datos_no_devuelve_indicadores(tablero):
    assert tablero.kpis(DashboardFilters(anios=(2030,))) is None
