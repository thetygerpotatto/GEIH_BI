"""HU 12–15, 19, 24, 25: métricas y gráficas del tablero que usan el hecho personas_mes."""
import pytest

from geih_bi.controllers.dashboard import DashboardController
from geih_bi.models.filters import DashboardFilters
from geih_bi.models.repositories import CubeRepository, FactRepository


def person(periodo=202501, sexo=1, condicion="ocupado", fex=100.0, dpto="76", **fields):
    doc = {"anio": periodo // 100, "mes": periodo % 100, "periodo": periodo, "dpto": dpto, "clase": 1,
           "sexo": sexo, "rango_edad": "29-44", "grupo_educativo": "media", "fex": fex, "pet": 1}
    if condicion == "ocupado":
        doc.update(ft=1, oci=1)
    elif condicion == "desocupado":
        doc.update(ft=1, dsi=1)
    else:
        doc.update(fft=1)
    doc.update(fields)
    return doc


PEOPLE = [
    person(sexo=1, rama_seccion="G", posicion_ocupacional=1, tamano_empresa=2, ingreso_laboral=2_000_000.0,
           horas_semanales=48, informal=0),
    person(sexo=2, rama_seccion="C", posicion_ocupacional=4, tamano_empresa=1, ingreso_laboral=1_000_000.0,
           horas_semanales=40, informal=1),
    person(sexo=2, fex=200.0, rama_seccion="G", posicion_ocupacional=4, tamano_empresa=1,
           ingreso_laboral=500_000.0, horas_semanales=20, informal=1),
    person(sexo=1, condicion="desocupado", semanas_buscando=10),
    person(sexo=2, condicion="inactivo"),
    person(periodo=202401, sexo=1, rama_seccion="G", ingreso_laboral=800_000.0, horas_semanales=40, informal=1),
]


@pytest.fixture
def controller(seeded_db):
    seeded_db["personas_mes"].insert_many([dict(p) for p in PEOPLE])
    return DashboardController(CubeRepository(seeded_db), FactRepository(seeded_db))


# ------------------------------------------------------------------ HU 19
def test_employment_filters_switch_to_fact_and_only_count_employed(controller):
    s = controller.kpis(DashboardFilters(anios=(2025,), ramas=("G",)))
    assert s.solo_ocupados
    assert s.muestra == 2
    assert s.actual.ocupados == pytest.approx(300)
    assert s.empleo.informalidad == pytest.approx(200 / 300 * 100)
    assert s.empleo.horas_promedio == pytest.approx((48 * 100 + 20 * 200) / 300)


def test_employment_filters_combine_with_and(controller):
    s = controller.kpis(DashboardFilters(anios=(2025,), ramas=("G",), posiciones=(4,), tamanos_empresa=(1,)))
    assert s.actual.ocupados == pytest.approx(200)


def test_without_employment_filters_the_cube_is_used(controller):
    s = controller.kpis(DashboardFilters(anios=(2025,), dptos=("76",)))
    assert not s.solo_ocupados
    assert s.actual.td == pytest.approx(10.0)  # valores del cubo sintético, no de PEOPLE


def test_employment_filters_need_the_fact_repository(seeded_db):
    controller = DashboardController(CubeRepository(seeded_db))
    with pytest.raises(RuntimeError, match="personas_mes"):
        controller.kpis(DashboardFilters(ramas=("G",)))


def test_rate_charts_ignore_employment_filters(controller):
    plain = controller.monthly_series(DashboardFilters(dptos=("76",)))
    filtered = controller.monthly_series(DashboardFilters(dptos=("76",), ramas=("G",)))
    assert filtered["td"].tolist() == pytest.approx(plain["td"].tolist())
    assert not controller.by_department(DashboardFilters(anios=(2025,), ramas=("G",))).empty


# ------------------------------------------------------------------ HU 13, 14
def test_employment_metrics_in_kpis_come_from_cube_sums(seeded_db):
    seeded_db["cubo_mensual"].update_many({}, {"$set": {"w_informal": 30.0, "w_informal_n": 100.0,
                                                        "w_semanas": 50.0, "w_semanas_n": 5.0}})
    s = DashboardController(CubeRepository(seeded_db)).kpis(DashboardFilters(anios=(2025,)))
    assert s.empleo.informalidad == pytest.approx(30.0)
    assert s.empleo.semanas_buscando == pytest.approx(10.0)


# ------------------------------------------------------------------ HU 15
def test_gender_gap_uses_both_sexes_even_if_one_is_filtered(controller):
    for sexos in ((), (1,)):
        gap = controller.gender_gap(DashboardFilters(anios=(2025,), dptos=("76",), sexos=sexos))
        assert (gap.td_hombres, gap.td_mujeres) == pytest.approx((8.0, 12.0))
        assert gap.brecha == pytest.approx(4.0)


def test_gender_gap_not_applicable(controller):
    assert controller.gender_gap(DashboardFilters(anios=(2025,), ramas=("G",))) is None
    assert controller.gender_gap(DashboardFilters(anios=(2019,))) is None
    assert controller.gender_gap(DashboardFilters(anios=(2025,), dptos=("11",))) is None  # solo hombres


# ------------------------------------------------------------------ HU 12
def test_income_summary_weighted_mean_and_median(controller):
    s = controller.income_summary(DashboardFilters(anios=(2025,)))
    assert s.promedio == pytest.approx((2_000_000 * 100 + 1_000_000 * 100 + 500_000 * 200) / 400)
    assert s.mediana == 500_000  # la mitad del peso está en 500.000
    assert s.ocupados_con_ingreso == 3


def test_income_summary_follows_filters_and_handles_no_data(controller):
    assert controller.income_summary(DashboardFilters(anios=(2025,), sexos=(1,))).mediana == 2_000_000
    assert controller.income_summary(DashboardFilters(anios=(2019,))) is None


def test_income_queries_are_cached(controller, seeded_db):
    filters = DashboardFilters(anios=(2025,))
    controller.income_summary(filters)
    seeded_db["personas_mes"].delete_many({})
    assert controller.income_summary(filters) is not None  # misma consulta: viene de la caché


# ------------------------------------------------------------------ HU 24
def test_employed_by_branch_sorted_with_share(controller):
    df = controller.employed_by_branch(DashboardFilters(anios=(2025,)))
    assert df["rama_seccion"].tolist() == ["G", "C"]
    assert df["ocupados"].tolist() == pytest.approx([300, 100])
    assert df["participacion"].tolist() == pytest.approx([75, 25])
    assert df.loc[0, "rama"] == "Comercio y reparación de vehículos"


def test_employed_by_branch_averages_months(controller):
    df = controller.employed_by_branch(DashboardFilters(anios=(2024, 2025), ramas=("G",)))
    assert df.loc[0, "ocupados"] == pytest.approx((300 + 100) / 2)


def test_employed_by_branch_empty(controller):
    assert controller.employed_by_branch(DashboardFilters(anios=(2019,))).empty


# ------------------------------------------------------------------ HU 25
def test_income_by_education_needs_minimum_sample(controller, seeded_db):
    assert controller.income_by_education(DashboardFilters(anios=(2025,))).empty  # 3 ocupados < 30
    seeded_db["personas_mes"].insert_many([
        person(periodo=202301, grupo_educativo="universitaria", ingreso_laboral=100_000.0 * k) for k in range(1, 41)
    ])
    stats = controller.income_by_education(DashboardFilters(anios=(2023,)))
    assert stats["grupo"].tolist() == ["Universitaria"]
    assert stats.loc[0, "mediana"] == 2_000_000
    assert stats.loc[0, "n"] == 40
