"""Exportación a CSV de datos agregados con los filtros activos (HU 30).

Cada archivo empieza con líneas de comentario (``#``) que indican la fuente, la fecha de generación y
los filtros aplicados. Solo se exportan tablas agregadas: el tablero nunca maneja registros de personas.
"""
from __future__ import annotations

import io
from datetime import datetime

import pandas as pd

from geih_bi.etl import catalogs
from geih_bi.models.filters import DashboardFilters

_FILTER_LABELS: list[tuple[str, str, dict | None]] = [
    ("anios", "Año", None),
    ("meses", "Mes", catalogs.MESES),
    ("dptos", "Departamento", catalogs.DEPARTAMENTOS),
    ("clases", "Zona", catalogs.CLASE),
    ("sexos", "Sexo", catalogs.SEXO),
    ("rangos_edad", "Rango de edad", None),
    ("grupos_educativos", "Nivel educativo", catalogs.GRUPO_EDUCATIVO),
    ("ramas", "Rama de actividad", catalogs.RAMA_SECCION),
    ("posiciones", "Posición ocupacional", catalogs.POSICION_OCUPACIONAL),
    ("tamanos_empresa", "Tamaño de empresa", catalogs.TAMANO_EMPRESA),
]


def describe_filters(filters: DashboardFilters) -> list[str]:
    """Una línea "Filtro: valores" por filtro; "Todos" cuando no hay selección."""
    lines = []
    for field, label, names in _FILTER_LABELS:
        values = getattr(filters, field)
        text = ", ".join(str(names.get(v, v)) if names else str(v) for v in values) if values else "Todos"
        lines.append(f"{label}: {text}")
    return lines


def to_csv(df: pd.DataFrame, title: str, filters: DashboardFilters, generated_at: datetime) -> bytes:
    """CSV (separador ``;`` y coma decimal, como lo abre Excel en español) con encabezado de metadatos."""
    buffer = io.StringIO()
    buffer.write(f"# GEIH BI - {title}\n")
    buffer.write("# Fuente: DANE, Gran Encuesta Integrada de Hogares (GEIH). Cifras expandidas con FEX_C18.\n")
    buffer.write(f"# Generado: {generated_at:%Y-%m-%d %H:%M}\n")
    for line in describe_filters(filters):
        buffer.write(f"# {line}\n")
    df.to_csv(buffer, sep=";", decimal=",", index=False, float_format="%.4f", lineterminator="\n")
    return buffer.getvalue().encode("utf-8-sig")
