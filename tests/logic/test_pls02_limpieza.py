"""PLS-02 – Depuración de datos y rangos de edad (prueba semántica, valores límite).

Rutinas: geih_bi/etl/transform.py::clean, _nullify, rango_edad (HU 6, HU 8).
Regla semántica: "sin dato" no es "inválido"; un registro sin factor de expansión se elimina.
"""
import pandas as pd
import pytest

from geih_bi.etl.transform import TransformReport, clean, rango_edad

VALIDO = {
    "fex": 1000.0, "edad": 35, "sexo": 1, "ingreso_laboral": 1_500_000.0,
    "horas_semanales": 48, "semanas_buscando": 4, "nivel_educativo": 10,
}
DTYPES = {
    "fex": "Float64", "edad": "Int64", "sexo": "Int64", "ingreso_laboral": "Float64",
    "horas_semanales": "Int64", "semanas_buscando": "Int64", "nivel_educativo": "Int64",
}


def _limpiar(**cambios):
    """Limpia un registro válido al que se le aplican ``cambios``."""
    df = pd.DataFrame([{**VALIDO, **cambios}]).astype(DTYPES)
    report = TransformReport()
    return clean(df, report), report


VALORES_LIMITE = [
    # caso,          campo,             valor,  ¿se conserva?
    ("PLS-02-C01", "edad", -1, False),
    ("PLS-02-C02", "edad", 0, True),
    ("PLS-02-C03", "edad", 110, True),
    ("PLS-02-C04", "edad", 111, False),
    ("PLS-02-C06a", "horas_semanales", 130, True),
    ("PLS-02-C06b", "horas_semanales", 131, False),
    ("PLS-02-C06c", "horas_semanales", -1, False),
    ("PLS-02-C07", "sexo", 3, False),
    ("PLS-02-C08", "ingreso_laboral", 0.0, True),
    ("PLS-02-C08b", "ingreso_laboral", -1.0, False),
    ("PLS-02-C11", "semanas_buscando", -1, False),
    ("PLS-02-C12", "nivel_educativo", 14, False),   # fuera del catálogo P3042 (1–13, 99)
    ("PLS-02-C12b", "nivel_educativo", 99, True),   # 99 = "No sabe, no informa": código válido del DANE
]


@pytest.mark.parametrize("caso,campo,valor,conserva", VALORES_LIMITE, ids=[c[0] for c in VALORES_LIMITE])
def test_valores_limite(caso, campo, valor, conserva):
    df, report = _limpiar(**{campo: valor})
    assert len(df) == 1, "anular un valor nunca elimina el registro"
    if conserva:
        assert df[campo].iloc[0] == valor
        assert campo not in report.values_nullified
    else:
        assert pd.isna(df[campo].iloc[0])
        assert report.values_nullified[campo] == 1


@pytest.mark.parametrize("campo", ["edad", "sexo", "horas_semanales", "nivel_educativo"])
def test_PLS_02_C05_sin_dato_no_se_cuenta_como_anulado(campo):
    df, report = _limpiar(**{campo: None})
    assert pd.isna(df[campo].iloc[0])
    assert campo not in report.values_nullified


@pytest.mark.parametrize("fex", [0.0, -5.0, None], ids=["cero", "negativo", "nulo"])
def test_PLS_02_C09_factor_invalido_elimina_el_registro(fex):
    df, report = _limpiar(fex=fex)
    assert df.empty
    assert report.invalid_weight_removed == 1
    assert report.values_nullified == {}


def test_PLS_02_C09b_factor_minimo_positivo_se_conserva():
    df, report = _limpiar(fex=0.01)
    assert len(df) == 1 and report.invalid_weight_removed == 0


RANGOS = [
    (0, "0-14"), (14, "0-14"), (15, "15-28"), (28, "15-28"), (29, "29-44"),
    (44, "29-44"), (45, "45-59"), (59, "45-59"), (60, "60+"), (110, "60+"),
]


@pytest.mark.parametrize("edad,rango", RANGOS, ids=[f"PLS-02-C10-edad{e}" for e, _ in RANGOS])
def test_PLS_02_C10_rangos_de_edad_cerrados_a_la_izquierda(edad, rango):
    assert rango_edad(pd.Series([edad], dtype="Int64")).iloc[0] == rango


def test_PLS_02_C10b_edad_sin_dato_no_tiene_rango():
    assert pd.isna(rango_edad(pd.Series([None], dtype="Int64")).iloc[0])
