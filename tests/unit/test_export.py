"""HU 30: exportación a CSV con filtros y fecha de generación."""
from datetime import datetime

import pandas as pd

from geih_bi.models.export import describe_filters, to_csv
from geih_bi.models.filters import DashboardFilters


def test_describe_filters_uses_catalog_names_and_todos():
    lines = describe_filters(DashboardFilters(anios=(2025,), dptos=("76", "11"), ramas=("G",), tamanos_empresa=(1,)))
    assert "Año: 2025" in lines
    assert "Departamento: Valle del Cauca, Bogotá D.C." in lines
    assert "Mes: Todos" in lines
    assert "Rama de actividad: Comercio y reparación de vehículos" in lines
    assert "Tamaño de empresa: Trabaja solo" in lines
    assert len(lines) == 10  # los 10 filtros del tablero


def test_csv_has_metadata_header_and_spanish_numbers():
    df = pd.DataFrame({"Indicador": ["Tasa de desempleo (%)"], "Valor": [8.25]})
    raw = to_csv(df, "Indicadores", DashboardFilters(anios=(2025,), sexos=(2,)), datetime(2026, 12, 6, 9, 30))
    assert raw.startswith("﻿".encode())  # BOM: Excel reconoce UTF-8
    text = raw.decode("utf-8-sig")
    lines = text.splitlines()
    assert lines[0] == "# GEIH BI - Indicadores"
    assert "# Generado: 2026-12-06 09:30" in lines
    assert "# Sexo: Mujer" in lines
    assert lines[-2:] == ["Indicador;Valor", "Tasa de desempleo (%);8,2500"]


def test_csv_round_trips_with_pandas():
    df = pd.DataFrame({"periodo": [202401, 202501], "td": [12.5, 10.0]})
    raw = to_csv(df, "Serie mensual", DashboardFilters(), datetime(2026, 1, 1))
    import io
    back = pd.read_csv(io.BytesIO(raw), sep=";", decimal=",", comment="#", encoding="utf-8-sig")
    pd.testing.assert_frame_equal(back, df)
