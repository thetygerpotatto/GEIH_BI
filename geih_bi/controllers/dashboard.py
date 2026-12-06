"""Controlador del tablero descriptivo (HU 10–15, 19, 21–25).

Las consultas van al cubo mensual, salvo cuando hay filtros de empleo (rama, posición ocupacional,
tamaño de empresa) o se necesita la distribución del ingreso: entonces van al hecho ``personas_mes``,
que tiene esos campos y devuelve las mismas medidas (``FactRepository``).
"""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass

import pandas as pd

from geih_bi.analytics.descriptive import (
    EmploymentMetrics,
    box_stats_by_group,
    employment_metrics,
    weighted_median,
)
from geih_bi.analytics.indicators import LaborIndicators, add_rates, indicators_from_sums
from geih_bi.etl import catalogs
from geih_bi.models.filters import DashboardFilters, FilterQueryBuilder
from geih_bi.models.repositories import CUBE_MEASURES, CubeRepository, FactRepository

MIN_SAMPLE = 30
_CACHE_SIZE = 16
EDUCATION_ORDER = [g for g in catalogs.GRUPO_EDUCATIVO if g != "sin_informacion"]


@dataclass(frozen=True)
class KpiSummary:
    actual: LaborIndicators
    anterior: LaborIndicators | None
    muestra: int
    meses: int
    empleo: EmploymentMetrics | None = None
    solo_ocupados: bool = False  # con filtros de empleo TD, TO, TGP, desocupados e inactivos no aplican

    @property
    def muestra_insuficiente(self) -> bool:
        return self.muestra < MIN_SAMPLE

    def variacion(self, campo: str) -> float | None:
        """Variación en puntos porcentuales frente al mismo periodo del año anterior."""
        if self.anterior is None:
            return None
        actual, anterior = getattr(self.actual, campo), getattr(self.anterior, campo)
        if actual is None or anterior is None:
            return None
        return actual - anterior


@dataclass(frozen=True)
class GenderGap:
    td_hombres: float
    td_mujeres: float

    @property
    def brecha(self) -> float:
        """TD de las mujeres menos TD de los hombres, en puntos porcentuales."""
        return self.td_mujeres - self.td_hombres


@dataclass(frozen=True)
class IncomeSummary:
    promedio: float
    mediana: float
    ocupados_con_ingreso: int


class DashboardController:
    def __init__(self, cube: CubeRepository, facts: FactRepository | None = None) -> None:
        self._cube = cube
        self._facts = facts
        self._incomes_cache: OrderedDict = OrderedDict()

    def _require_facts(self) -> FactRepository:
        if self._facts is None:
            raise RuntimeError("esta consulta necesita el hecho personas_mes (FactRepository)")
        return self._facts

    def _source(self, filters: DashboardFilters):
        return self._require_facts() if filters.has_employment_filters else self._cube

    def _by_period(self, filters: DashboardFilters) -> pd.DataFrame:
        return self._source(filters).aggregate(FilterQueryBuilder.from_filters(filters), ["periodo"])

    def _indicators(self, filters: DashboardFilters) -> tuple[LaborIndicators, int, int, dict] | None:
        df = self._by_period(filters)
        if df.empty:
            return None
        sums = df[CUBE_MEASURES].sum().to_dict()
        return indicators_from_sums(sums, n_months=len(df)), int(sums["n"]), len(df), sums

    def kpis(self, filters: DashboardFilters) -> KpiSummary | None:
        current = self._indicators(filters)
        if current is None:
            return None
        previous_filters = filters.previous_year()
        previous = self._indicators(previous_filters) if previous_filters else None
        indicators, sample, months, sums = current
        return KpiSummary(
            actual=indicators,
            anterior=previous[0] if previous else None,
            muestra=sample,
            meses=months,
            empleo=employment_metrics(sums),
            solo_ocupados=filters.has_employment_filters,
        )

    def gender_gap(self, filters: DashboardFilters) -> GenderGap | None:
        """TD por sexo con los demás filtros (HU 15). No aplica con filtros de empleo."""
        if filters.has_employment_filters:
            return None
        df = self._cube.aggregate(FilterQueryBuilder.from_filters(filters.without_sex()), ["sexo"])
        if df.empty:
            return None
        rates = add_rates(df).set_index("sexo")["td"]
        if 1 not in rates.index or 2 not in rates.index or rates[[1, 2]].isna().any():
            return None
        return GenderGap(td_hombres=float(rates[1]), td_mujeres=float(rates[2]))

    # ------------------------------------------------------- ingreso (hecho)
    def _incomes(self, filters: DashboardFilters) -> pd.DataFrame:
        key = filters
        if key not in self._incomes_cache:
            match = FilterQueryBuilder.from_filters(filters)
            self._incomes_cache[key] = self._require_facts().incomes(match, extra_fields=("grupo_educativo",))
            if len(self._incomes_cache) > _CACHE_SIZE:
                self._incomes_cache.popitem(last=False)
        self._incomes_cache.move_to_end(key)
        return self._incomes_cache[key]

    def income_summary(self, filters: DashboardFilters) -> IncomeSummary | None:
        """Ingreso laboral promedio y mediano ponderados de los ocupados con ingreso > 0 (HU 12)."""
        df = self._incomes(filters)
        if df.empty:
            return None
        weights = df["fex"].astype(float)
        values = df["ingreso_laboral"].astype(float)
        return IncomeSummary(
            promedio=float((values * weights).sum() / weights.sum()),
            mediana=float(weighted_median(values, weights)),
            ocupados_con_ingreso=len(df),
        )

    def income_by_education(self, filters: DashboardFilters) -> pd.DataFrame:
        """Diagrama de cajas del ingreso por grupo educativo (HU 25)."""
        df = self._incomes(filters)
        if df.empty:
            return pd.DataFrame()
        stats = box_stats_by_group(df, "grupo_educativo", order=EDUCATION_ORDER)
        stats = stats[stats["n"] >= MIN_SAMPLE].copy()
        stats["grupo"] = stats["grupo_educativo"].map(catalogs.GRUPO_EDUCATIVO)
        return stats.reset_index(drop=True)

    def employed_by_branch(self, filters: DashboardFilters) -> pd.DataFrame:
        """Ocupados (promedio mensual) y participación por sección CIIU (HU 24)."""
        match = {**FilterQueryBuilder.from_filters(filters), "oci": 1}
        df = self._require_facts().aggregate(match, ["periodo", "rama_seccion"])
        df = df.dropna(subset=["rama_seccion"])
        if df.empty:
            return pd.DataFrame()
        months = df["periodo"].nunique()
        out = df.groupby("rama_seccion", as_index=False).agg(w_oci=("w_oci", "sum"), n=("n", "sum"))
        out["ocupados"] = out["w_oci"] / months
        out["participacion"] = out["ocupados"] / out["ocupados"].sum() * 100
        out["rama"] = out["rama_seccion"].map(catalogs.RAMA_SECCION).fillna(out["rama_seccion"])
        out = out.sort_values("ocupados", ascending=False)
        return out[["rama_seccion", "rama", "ocupados", "participacion", "n"]].reset_index(drop=True)

    # ------------------------------------------- gráficas sobre el cubo (tasas)
    def monthly_series(self, filters: DashboardFilters) -> pd.DataFrame:
        """TD/TO/TGP mes a mes para todo el histórico (respeta los filtros no temporales).

        Las tasas se calculan sobre toda la población: los filtros de empleo no se aplican aquí.
        """
        df = self._by_period(filters.without_time().without_employment())
        if df.empty:
            return df
        df = add_rates(df).sort_values("periodo")
        df["fecha"] = pd.to_datetime(df["periodo"].astype(str), format="%Y%m")
        return df[["periodo", "fecha", "td", "to", "tgp", "n"]].reset_index(drop=True)

    def by_department(self, filters: DashboardFilters) -> pd.DataFrame:
        df = self._cube.aggregate(FilterQueryBuilder.from_filters(filters.without_employment()), ["dpto"])
        if df.empty:
            return df
        df = add_rates(df)
        df["departamento"] = df["dpto"].map(catalogs.DEPARTAMENTOS).fillna(df["dpto"])
        df = df[df["n"] >= MIN_SAMPLE].sort_values("td", ascending=False)
        return df[["dpto", "departamento", "td", "to", "tgp", "n"]].reset_index(drop=True)

    def by_sex_and_age(self, filters: DashboardFilters) -> pd.DataFrame:
        df = self._cube.aggregate(FilterQueryBuilder.from_filters(filters.without_employment()),
                                  ["sexo", "rango_edad"])
        if df.empty:
            return df
        df = add_rates(df).dropna(subset=["td", "sexo", "rango_edad"])
        df = df[df["rango_edad"] != "0-14"]
        df["sexo_nombre"] = df["sexo"].map(catalogs.SEXO)
        order = [r[2] for r in catalogs.RANGOS_EDAD]
        df["orden"] = df["rango_edad"].map(order.index)
        return df.sort_values(["orden", "sexo"])[["sexo", "sexo_nombre", "rango_edad", "td", "n"]].reset_index(
            drop=True
        )

    def available_years(self) -> list[int]:
        return sorted({p // 100 for p in self._cube.available_periods()})
