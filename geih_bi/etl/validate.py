"""Reglas de calidad de datos aplicadas al resultado de cada mes."""
from __future__ import annotations

import math

import pandas as pd

TD_RANGE = (3.0, 30.0)  # rango plausible de la TD nacional mensual


def validate_month(df: pd.DataFrame, td: float | None) -> list[str]:
    """Devuelve la lista de problemas encontrados (vacía si el mes es válido)."""
    issues: list[str] = []
    periods = df["periodo"].dropna().unique()
    if len(periods) != 1:
        issues.append(f"se esperaba un único periodo y hay {sorted(int(p) for p in periods)}")
    # Las banderas llegan como 1/NA (Int8 nulable); NA significa "no", igual que en weighted_sums.
    # Sin fillna, cualquier comparación con NA da NA y .any() la ignora (defecto DM-P01).
    flags = df[["pet", "ft", "oci", "dsi"]].fillna(0)
    if (flags["ft"] != (flags["oci"] + flags["dsi"])).any():
        issues.append("FT != OCI + DSI en algunos registros")
    if ((flags["oci"] == 1) & (flags["pet"] != 1)).any():
        issues.append("hay ocupados fuera de la PET")
    # D-01-1: toda persona fuera de la fuerza de trabajo también pertenece a la PET.
    if "fft" in df and ((df["fft"].fillna(0) == 1) & (flags["pet"] != 1)).any():
        issues.append("hay personas fuera de la fuerza de trabajo que no pertenecen a la PET")
    if df["dpto"].isna().any():
        issues.append("registros sin departamento")
    if td is None or math.isnan(td):  # NaN: ver D-03-1 / DM-P02
        issues.append("TD no calculable (fuerza de trabajo vacía)")
    elif not TD_RANGE[0] <= td <= TD_RANGE[1]:
        issues.append(f"TD fuera de rango plausible: {td:.2f}%")
    return issues
