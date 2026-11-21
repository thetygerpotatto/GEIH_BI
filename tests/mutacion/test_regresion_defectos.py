"""Pruebas de regresión de los defectos de producto hallados durante la investigación de mutación.

DM-P01: banderas nulas (NA) anulaban las reglas FT = OCI + DSI y "ocupados fuera de la PET".
DM-P02: una TD NaN se reportaba como "TD fuera de rango plausible: nan%".
DM-P03: el mensaje de periodos mostraba la representación de numpy (np.int64(...)).
"""
import math

import pandas as pd

from geih_bi.etl.validate import validate_month

FLAGS = ("pet", "ft", "oci", "dsi")


def _mes_nullable(**overrides):
    """Mes con banderas Int8 nulables, como las produce etl.transform (1 o NA, nunca 0)."""
    data = {"periodo": [202501, 202501], "dpto": ["76", "11"],
            "pet": [1, 1], "ft": [1, 1], "oci": [1, None], "dsi": [None, 1]}
    data.update(overrides)
    df = pd.DataFrame(data)
    for col in FLAGS:
        df[col] = df[col].astype("Int8")
    return df


def test_dm_p01_mes_real_con_banderas_na_es_valido():
    assert validate_month(_mes_nullable(), td=10.0) == []


def test_dm_p01_ft_inconsistente_con_banderas_na_se_detecta():
    # FT = 1 pero no es ocupado ni desocupado (OCI = DSI = NA)
    issues = validate_month(_mes_nullable(oci=[None, None], dsi=[None, 1]), td=10.0)
    assert issues == ["FT != OCI + DSI en algunos registros"]


def test_dm_p01_ocupado_con_pet_na_se_detecta():
    issues = validate_month(_mes_nullable(pet=[None, 1]), td=10.0)
    assert issues == ["hay ocupados fuera de la PET"]


def test_dm_p02_td_nan_no_es_calculable():
    assert validate_month(_mes_nullable(), td=math.nan) == ["TD no calculable (fuerza de trabajo vacía)"]


def test_dm_p03_mensaje_de_periodos_legible():
    issues = validate_month(_mes_nullable(periodo=[202501, 202502]), td=10.0)
    assert issues == ["se esperaba un único periodo y hay [202501, 202502]"]
