"""Métricas descriptivas complementarias (HU 12–15, 25), ponderadas por FEX_C18.

Las medias se reconstruyen con las sumas ponderadas del cubo (``w_x / w_x_n``); la mediana y los
cuartiles del ingreso necesitan la distribución completa y se calculan sobre ``personas_mes``.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


def weighted_mean(total: float, weight: float) -> float | None:
    return total / weight if weight else None


@dataclass(frozen=True)
class EmploymentMetrics:
    """Condiciones del empleo para la selección actual."""

    ingreso_promedio: float | None   # pesos corrientes, ocupados con ingreso > 0 (HU 12)
    horas_promedio: float | None     # horas semanales de los ocupados (HU 14)
    semanas_buscando: float | None   # semanas que llevan buscando empleo los desocupados (HU 14)
    informalidad: float | None       # % de ocupados que no cotizan a pensión (HU 13)


def employment_metrics(sums: dict[str, float]) -> EmploymentMetrics:
    informal = weighted_mean(sums.get("w_informal", 0.0), sums.get("w_informal_n", 0.0))
    return EmploymentMetrics(
        ingreso_promedio=weighted_mean(sums.get("w_ingreso", 0.0), sums.get("w_ingreso_n", 0.0)),
        horas_promedio=weighted_mean(sums.get("w_horas", 0.0), sums.get("w_horas_n", 0.0)),
        semanas_buscando=weighted_mean(sums.get("w_semanas", 0.0), sums.get("w_semanas_n", 0.0)),
        informalidad=None if informal is None else informal * 100,
    )


def weighted_quantiles(values, weights, quantiles) -> np.ndarray:
    """Cuantiles ponderados: el menor valor cuyo peso acumulado alcanza la fracción ``q`` del total.

    Con pesos iguales coincide con el cuantil "inferior" de la muestra (``method="inverted_cdf"``).
    """
    values = np.asarray(values, dtype=float)
    weights = np.asarray(weights, dtype=float)
    if values.size == 0 or weights.sum() <= 0:
        return np.full(len(quantiles), np.nan)
    order = np.argsort(values, kind="stable")
    values, weights = values[order], weights[order]
    cumulative = np.cumsum(weights) / weights.sum()
    idx = np.searchsorted(cumulative, np.asarray(quantiles, dtype=float), side="left")
    return values[np.clip(idx, 0, values.size - 1)]


def weighted_median(values, weights) -> float | None:
    result = weighted_quantiles(values, weights, [0.5])[0]
    return None if np.isnan(result) else float(result)


@dataclass(frozen=True)
class BoxStats:
    """Resumen de cinco números de un diagrama de cajas (bigotes a 1,5 RIC, acotados a los datos)."""

    q1: float
    mediana: float
    q3: float
    bigote_inferior: float
    bigote_superior: float
    media: float
    n: int


def box_stats(values, weights) -> BoxStats | None:
    values = np.asarray(values, dtype=float)
    weights = np.asarray(weights, dtype=float)
    if values.size == 0 or weights.sum() <= 0:
        return None
    q1, median, q3 = weighted_quantiles(values, weights, [0.25, 0.5, 0.75])
    iqr = q3 - q1
    inside = values[(values >= q1 - 1.5 * iqr) & (values <= q3 + 1.5 * iqr)]
    return BoxStats(
        q1=float(q1), mediana=float(median), q3=float(q3),
        bigote_inferior=float(inside.min()), bigote_superior=float(inside.max()),
        media=float(np.average(values, weights=weights)), n=int(values.size),
    )


def box_stats_by_group(df: pd.DataFrame, group: str, value: str = "ingreso_laboral",
                       weight: str = "fex", order: list | None = None) -> pd.DataFrame:
    """Una fila de ``BoxStats`` por grupo, en el orden indicado. Los atípicos solo se excluyen de los
    bigotes (la visualización); la media y los cuartiles usan todos los valores."""
    rows = []
    groups = order if order is not None else sorted(df[group].dropna().unique())
    for key in groups:
        part = df[df[group] == key]
        stats = box_stats(part[value], part[weight])
        if stats is not None:
            rows.append({group: key, **stats.__dict__})
    columns = [group, *BoxStats.__dataclass_fields__]
    return pd.DataFrame(rows, columns=columns)
