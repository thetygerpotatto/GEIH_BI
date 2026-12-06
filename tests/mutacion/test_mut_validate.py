"""Suite S2 — pruebas dirigidas por mutantes sobrevivientes de etl/validate.py.

Cada prueba indica el ID del caso (MUT-VAL-xx) y el mutante de mutmut que mata.
Técnicas: valores límite y oráculo exacto (lista completa en lugar de subcadena).
"""
import pandas as pd
import pytest

from geih_bi.etl.validate import TD_RANGE, validate_month


def _frame(**overrides):
    data = {"periodo": [202501, 202501], "dpto": ["76", "11"],
            "pet": [1, 1], "ft": [1, 1], "oci": [1, 0], "dsi": [0, 1]}
    data.update(overrides)
    return pd.DataFrame(data)


# MUT-VAL-01 — mata validate_month__46 (`3.0 <= td` -> `3.0 < td`)
# MUT-VAL-02 — mata validate_month__47 (`td <= 30.0` -> `td < 30.0`)
@pytest.mark.parametrize("td", [TD_RANGE[0], TD_RANGE[1]])
def test_mut_val_limites_exactos_del_rango_son_validos(td):
    assert validate_month(_frame(), td=td) == []


# MUT-VAL-01/02 (complemento): justo fuera del rango se reporta con el valor formateado
@pytest.mark.parametrize("td, texto", [(2.99, "2.99"), (30.01, "30.01")])
def test_mut_val_justo_fuera_del_rango(td, texto):
    assert validate_month(_frame(), td=td) == [f"TD fuera de rango plausible: {texto}%"]


# MUT-VAL-03 — mata validate_month__41 y __43 (mensaje de TD no calculable alterado)
def test_mut_val_td_no_calculable_mensaje_exacto():
    assert validate_month(_frame(), td=None) == ["TD no calculable (fuerza de trabajo vacía)"]


# MUT-VAL-04 — mata validate_month__31 (mensaje de ocupados fuera de la PET alterado)
def test_mut_val_ocupados_fuera_pet_mensaje_exacto():
    assert validate_month(_frame(pet=[0, 1]), td=10.0) == ["hay ocupados fuera de la PET"]


# MUT-VAL-05 — mata validate_month__37 (mensaje de departamento alterado)
def test_mut_val_sin_departamento_mensaje_exacto():
    assert validate_month(_frame(dpto=["76", None]), td=10.0) == ["registros sin departamento"]


# MUT-VAL-06 — oráculo exacto para las reglas restantes (periodos y FT = OCI + DSI)
def test_mut_val_periodos_mezclados_y_ft_inconsistente_mensajes_exactos():
    issues = validate_month(_frame(periodo=[202501, 202502]), td=10.0)
    assert len(issues) == 1
    assert issues[0].startswith("se esperaba un único periodo y hay [")
    assert "202501" in issues[0] and "202502" in issues[0]
    assert validate_month(_frame(ft=[1, 0]), td=10.0) == ["FT != OCI + DSI en algunos registros"]


# MUT-VAL-07 — un mes sin periodo válido (todo NaN) también se reporta
def test_mut_val_sin_periodos():
    issues = validate_month(_frame(periodo=[None, None]), td=10.0)
    assert issues == ["se esperaba un único periodo y hay []"]


# MUT-VAL-08 — todas las reglas a la vez: lista completa y en orden
def test_mut_val_todas_las_reglas_en_orden():
    issues = validate_month(
        _frame(periodo=[202501, 202502], ft=[1, 0], pet=[0, 1], dpto=["76", None]), td=None)
    assert len(issues) == 5
    assert issues[0].startswith("se esperaba un único periodo y hay [")
    assert issues[1:] == ["FT != OCI + DSI en algunos registros", "hay ocupados fuera de la PET",
                          "registros sin departamento", "TD no calculable (fuerza de trabajo vacía)"]
