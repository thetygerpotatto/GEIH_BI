"""PLS-01 – Clasificación de la condición laboral (prueba de lógica, tabla de decisión).

Rutina: geih_bi/etl/transform.py::condicion_laboral (HU 6).
Condiciones evaluadas en orden de prioridad: oci → dsi → fft → pet → fuera_pet. V(G) = 5.
"""
import pandas as pd
import pytest

from geih_bi.etl.transform import condicion_laboral
from geih_bi.etl.validate import validate_month

NA = pd.NA

TABLA_DE_DECISION = [
    # caso,         oci, dsi, fft, pet, esperado
    ("PLS-01-C01", 1, 0, 0, 1, "ocupado"),
    ("PLS-01-C02", 0, 1, 0, 1, "desocupado"),
    ("PLS-01-C03", 0, 0, 1, 1, "inactivo"),
    ("PLS-01-C04", 0, 0, 0, 1, "inactivo"),
    ("PLS-01-C05", 0, 0, 0, 0, "fuera_pet"),
    ("PLS-01-C06", NA, NA, NA, NA, "fuera_pet"),
]


def _personas(*filas):
    """DataFrame con las banderas tipadas como las deja cast_types (Int8 con nulos)."""
    oci, dsi, fft, pet = zip(*filas)
    return pd.DataFrame({"oci": oci, "dsi": dsi, "fft": fft, "pet": pet}, dtype="Int8")


def _mes(oci, dsi, fft, pet, ft):
    """Un mes de una sola persona para validate_month."""
    return pd.DataFrame({
        "periodo": [202501], "dpto": ["76"],
        "oci": [oci], "dsi": [dsi], "fft": [fft], "pet": [pet], "ft": [ft],
    })


@pytest.mark.parametrize("caso,oci,dsi,fft,pet,esperado", TABLA_DE_DECISION,
                         ids=[c[0] for c in TABLA_DE_DECISION])
def test_tabla_de_decision(caso, oci, dsi, fft, pet, esperado):
    assert condicion_laboral(_personas((oci, dsi, fft, pet))).iloc[0] == esperado


def test_PLS_01_C07_dato_contradictorio_es_detectado_por_la_validacion():
    """oci=1 y dsi=1 a la vez: la clasificación prioriza 'ocupado', pero el mes debe marcarse."""
    assert condicion_laboral(_personas((1, 1, 0, 1))).iloc[0] == "ocupado"
    problemas = validate_month(_mes(oci=1, dsi=1, fft=0, pet=1, ft=1), td=10.0)
    assert "FT != OCI + DSI en algunos registros" in problemas


@pytest.mark.xfail(strict=True, reason="D-01-1: validate_month no verifica que FFT ⊂ PET")
def test_PLS_01_C08_inactivo_fuera_de_la_pet_es_detectado():
    """fft=1 con pet=0 es imposible según el DANE: se clasifica 'inactivo' y ninguna regla lo reporta."""
    assert condicion_laboral(_personas((0, 0, 1, 0))).iloc[0] == "inactivo"
    problemas = validate_month(_mes(oci=0, dsi=0, fft=1, pet=0, ft=0), td=10.0)
    assert problemas, "una persona fuera de la fuerza de trabajo debe pertenecer a la PET"


def test_PLS_01_C09_categorias_excluyentes_y_completas():
    """Cada persona recibe exactamente una de las 4 categorías del catálogo."""
    filas = [c[1:5] for c in TABLA_DE_DECISION]
    resultado = condicion_laboral(_personas(*filas))
    assert len(resultado) == len(filas)
    assert set(resultado) <= {"ocupado", "desocupado", "inactivo", "fuera_pet"}
    assert resultado.notna().all()
