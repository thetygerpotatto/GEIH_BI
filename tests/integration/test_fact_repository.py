"""El hecho personas_mes y el cubo deben dar las mismas medidas (HU 12–14, 19, 24).

``FactRepository`` recalcula en MongoDB las sumas que ``build_monthly_cube`` precalcula con pandas;
si las dos fórmulas divergen, el tablero mostraría cifras distintas al activar un filtro de empleo.
"""
import pytest

from geih_bi.etl.extract import discover_archives
from geih_bi.etl.pipeline import ETLPipeline
from geih_bi.models.repositories import CUBE_MEASURES, CubeRepository, FactRepository
from tests.conftest import build_month_zip


@pytest.fixture
def loaded_db(tmp_path, mongo_db):
    (tmp_path / "2025" / "zipfiles").mkdir(parents=True)
    build_month_zip(tmp_path / "2025" / "zipfiles" / "Enero 2025.zip")
    pipeline = ETLPipeline(tmp_path / "processed")
    pipeline.process(discover_archives(tmp_path, (2025,)))
    pipeline.load(mongo_db)
    return mongo_db


@pytest.mark.parametrize("group_by", [[], ["sexo"], ["rango_edad", "clase"]])
def test_fact_and_cube_measures_match(loaded_db, group_by):
    cube = CubeRepository(loaded_db).aggregate({"periodo": 202501}, group_by).sort_values(group_by or ["n"])
    fact = FactRepository(loaded_db).aggregate({"periodo": 202501}, group_by).sort_values(group_by or ["n"])
    assert len(cube) == len(fact)
    for measure in CUBE_MEASURES:
        assert fact[measure].tolist() == pytest.approx(cube[measure].tolist()), measure


def test_fact_only_filters(loaded_db):
    # el ocupado 1 está en la rama 62 (J) y la ocupada 2 en la 47 (G)
    facts = FactRepository(loaded_db)
    df = facts.aggregate({"rama_seccion": "G"}, [])
    assert (df.loc[0, "n"], df.loc[0, "w_oci"], df.loc[0, "w_dsi"]) == (1, pytest.approx(1000.5), 0)
    assert df.loc[0, "w_informal"] == pytest.approx(1000.5)  # no cotiza a pensión


def test_incomes_only_returns_employed_with_income(loaded_db):
    df = FactRepository(loaded_db).incomes({"periodo": 202501}, extra_fields=("grupo_educativo",))
    assert sorted(df["ingreso_laboral"]) == [900000.0, 3000000.0]
    assert list(df.columns) == ["ingreso_laboral", "fex", "grupo_educativo"]
