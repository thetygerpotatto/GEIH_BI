"""Vista del tablero descriptivo.

Filtros (HU 16–20), métricas (HU 10–15), gráficas (HU 21–25) y exportación (HU 30).
"""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

from geih_bi.controllers.dashboard import MIN_SAMPLE, DashboardController, KpiSummary
from geih_bi.core.permissions import Feature, has_feature
from geih_bi.etl import catalogs
from geih_bi.models import export
from geih_bi.models.filters import DashboardFilters
from geih_bi.models.user import User
from geih_bi.views import charts, ui
from geih_bi.views.formatting import fmt_gap, fmt_int, fmt_money, fmt_number, fmt_pct, fmt_pp, fmt_thousands

FILTER_KEYS = ["f_anios", "f_meses", "f_dptos", "f_clases", "f_sexos", "f_edades", "f_educacion",
               "f_ramas", "f_posiciones", "f_tamanos"]
_PENDING_DPTO = "dpto_desde_grafica"
EDADES = [r[2] for r in catalogs.RANGOS_EDAD if r[2] != "0-14"]
GRUPOS_EDUCATIVOS = [g for g in catalogs.GRUPO_EDUCATIVO if g != "sin_informacion"]
NO_APLICA = "No aplica"
_NO_APLICA_HELP = "No aplica con filtros de empleo: rama, posición y tamaño de empresa solo describen a ocupados."
LOCAL_TZ = ZoneInfo("America/Bogota")


def _reset_filters(default_year: int) -> None:
    for key in FILTER_KEYS:
        st.session_state.pop(key, None)
    st.session_state["f_anios"] = [default_year]


def _filters(years: list[int]) -> DashboardFilters:
    default_year = years[-1]
    st.session_state.setdefault("f_anios", [default_year])
    pending = st.session_state.pop(_PENDING_DPTO, None)
    if pending:
        st.session_state["f_dptos"] = [pending]

    box = st.container(border=True)
    box.markdown(":material/filter_alt: **Filtros**")
    widths = [1, 1.4, 1.6, 1.2]
    row1 = box.columns(widths)
    anios = row1[0].multiselect("Año", years, key="f_anios", placeholder="Todos")
    meses = row1[1].multiselect("Mes", list(catalogs.MESES), key="f_meses",
                                format_func=catalogs.MESES.get, placeholder="Todos")
    dptos = row1[2].multiselect("Departamento", list(catalogs.DEPARTAMENTOS), key="f_dptos",
                                format_func=catalogs.DEPARTAMENTOS.get, placeholder="Todos")
    clases = row1[3].multiselect("Zona", list(catalogs.CLASE), key="f_clases",
                                 format_func=catalogs.CLASE.get, placeholder="Todas")
    row2 = box.columns(widths)
    sexos = row2[0].multiselect("Sexo", list(catalogs.SEXO), key="f_sexos",
                                format_func=catalogs.SEXO.get, placeholder="Todos")
    edades = row2[1].multiselect("Rango de edad", EDADES, key="f_edades", placeholder="Todos")
    educacion = row2[2].multiselect("Nivel educativo", GRUPOS_EDUCATIVOS, key="f_educacion",
                                    format_func=catalogs.GRUPO_EDUCATIVO.get, placeholder="Todos")
    ramas = row2[3].multiselect("Rama de actividad", list(catalogs.RAMA_SECCION), key="f_ramas",
                                format_func=lambda c: f"{c} · {catalogs.RAMA_SECCION[c]}", placeholder="Todas",
                                help="Sección CIIU Rev. 4 del empleo principal. Solo aplica a ocupados.")
    row3 = box.columns(widths, vertical_alignment="bottom")
    posiciones = row3[0].multiselect("Posición ocupacional", list(catalogs.POSICION_OCUPACIONAL),
                                     key="f_posiciones", format_func=catalogs.POSICION_OCUPACIONAL.get,
                                     placeholder="Todas", help="Solo aplica a ocupados.")
    tamanos = row3[1].multiselect("Tamaño de empresa", list(catalogs.TAMANO_EMPRESA), key="f_tamanos",
                                  format_func=catalogs.TAMANO_EMPRESA.get, placeholder="Todos",
                                  help="Personas que trabajan en la empresa. Solo aplica a ocupados.")
    row3[3].button("Limpiar filtros", on_click=_reset_filters, args=(default_year,), width="stretch",
                   icon=":material/filter_alt_off:")

    return DashboardFilters(
        anios=tuple(anios), meses=tuple(meses), dptos=tuple(dptos), clases=tuple(clases),
        sexos=tuple(sexos), rangos_edad=tuple(edades), grupos_educativos=tuple(educacion),
        ramas=tuple(ramas), posiciones=tuple(posiciones), tamanos_empresa=tuple(tamanos),
    )


def _rate_metric(col, label: str, value, delta, help_text: str, solo_ocupados: bool, **kwargs) -> None:
    if solo_ocupados:
        col.metric(label, NO_APLICA, border=True, help=_NO_APLICA_HELP)
    else:
        col.metric(label, value, delta, border=True, help=help_text, **kwargs)


def _kpis(controller: DashboardController, filters: DashboardFilters) -> KpiSummary | None:
    summary = controller.kpis(filters)
    if summary is None:
        st.warning("No hay datos para la combinación de filtros seleccionada.")
        return None
    if summary.muestra_insuficiente:
        st.warning(f"Muestra insuficiente ({summary.muestra} encuestados, mínimo {MIN_SAMPLE}): "
                   "las cifras no son representativas.")
    if summary.solo_ocupados:
        st.info("Con filtros de empleo solo se cuentan ocupados: las tasas, los desocupados y la población "
                "fuera de la fuerza de trabajo no aplican.", icon=":material/info:")
    ind = summary.actual
    solo = summary.solo_ocupados
    comparison = "frente al mismo periodo del año anterior" if summary.anterior else ""
    cols = st.columns(3)
    _rate_metric(cols[0], "Tasa de desempleo (TD)", fmt_pct(ind.td), fmt_pp(summary.variacion("td")),
                 f"Desocupados / fuerza de trabajo. Variación {comparison}.", solo, delta_color="inverse")
    _rate_metric(cols[1], "Tasa de ocupación (TO)", fmt_pct(ind.to), fmt_pp(summary.variacion("to")),
                 f"Ocupados / población en edad de trabajar. Variación {comparison}.", solo)
    _rate_metric(cols[2], "Tasa global de participación (TGP)", fmt_pct(ind.tgp), fmt_pp(summary.variacion("tgp")),
                 f"Fuerza de trabajo / población en edad de trabajar. Variación {comparison}.", solo)
    cols = st.columns(3)
    note = " (promedio mensual)" if summary.meses > 1 else ""
    cols[0].metric(f"Ocupados{note}", fmt_thousands(ind.ocupados), border=True)
    _rate_metric(cols[1], f"Desocupados{note}", fmt_thousands(ind.desocupados), None, "", solo)
    _rate_metric(cols[2], f"Fuera de la fuerza de trabajo{note}", fmt_thousands(ind.inactivos), None, "", solo)
    return summary


def _employment_kpis(controller: DashboardController, filters: DashboardFilters, summary: KpiSummary,
                     user: User) -> dict[str, float | None]:
    """Condiciones del empleo (HU 12–15). Devuelve los valores para la exportación."""
    st.markdown("**Condiciones del empleo**")
    empleo = summary.empleo
    gap = controller.gender_gap(filters)
    values: dict[str, float | None] = {"Informalidad (%)": empleo.informalidad,
                                       "Brecha de género en la TD (p.p.)": gap.brecha if gap else None}
    informal_help = ("Ocupados que no cotizan a pensión / ocupados con dato de cotización; los pensionados "
                     "cuentan como formales. Es una aproximación (proxy) a la definición oficial del DANE.")
    gap_help = ("TD de las mujeres menos TD de los hombres, con los demás filtros activos."
                + (f" Mujeres {fmt_pct(gap.td_mujeres)} · hombres {fmt_pct(gap.td_hombres)}." if gap else ""))

    def gap_metric(col):
        if summary.solo_ocupados:
            col.metric("Brecha de género en la TD", NO_APLICA, border=True, help=_NO_APLICA_HELP)
        else:
            col.metric("Brecha de género en la TD", fmt_gap(gap.brecha if gap else None), border=True,
                       help=gap_help)

    if not has_feature(user.rol, Feature.METRICAS_INGRESO_HORAS):
        cols = st.columns(3)
        cols[0].metric("Tasa de informalidad (proxy)", fmt_pct(empleo.informalidad), border=True, help=informal_help)
        gap_metric(cols[1])
    else:
        income = controller.income_summary(filters)
        values.update({
            "Ingreso laboral promedio ($)": income.promedio if income else None,
            "Ingreso laboral mediano ($)": income.mediana if income else None,
            "Horas semanales promedio": empleo.horas_promedio,
            "Semanas buscando empleo (promedio)": empleo.semanas_buscando,
        })
        income_help = "Ocupados con ingreso laboral mayor a cero, ponderado por el factor de expansión. Pesos corrientes."
        cols = st.columns(3)
        cols[0].metric("Ingreso laboral promedio", fmt_money(income.promedio if income else None), border=True,
                       help=income_help)
        cols[1].metric("Ingreso laboral mediano", fmt_money(income.mediana if income else None), border=True,
                       help=income_help)
        cols[2].metric("Tasa de informalidad (proxy)", fmt_pct(empleo.informalidad), border=True, help=informal_help)
        cols = st.columns(3)
        cols[0].metric("Horas semanales promedio", fmt_number(empleo.horas_promedio, 1, " h"), border=True,
                       help="Horas trabajadas a la semana por los ocupados; se excluyen valores mayores a 130.")
        if summary.solo_ocupados:
            cols[1].metric("Semanas buscando empleo", NO_APLICA, border=True, help=_NO_APLICA_HELP)
        else:
            cols[1].metric("Semanas buscando empleo", fmt_number(empleo.semanas_buscando, 1, " sem."), border=True,
                           help="Semanas promedio que llevan buscando trabajo los desocupados.")
        gap_metric(cols[2])
    ui.note(f"{summary.meses} mes(es) · {fmt_int(summary.muestra)} encuestados · "
            "cifras expandidas con el factor FEX_C18 · Fuente: DANE, GEIH.")
    return values


def _monthly_chart(controller: DashboardController, filters: DashboardFilters) -> pd.DataFrame:
    series = controller.monthly_series(filters)
    if series.empty:
        return series
    st.plotly_chart(charts.monthly_rates(series, dark=ui.is_dark()), width="stretch", key="g_mensual")
    if filters.has_employment_filters:
        ui.note("Las tasas se calculan sobre toda la población: esta gráfica no aplica los filtros de empleo.")
    with st.expander("Ver datos de la serie mensual"):
        st.dataframe(series[["periodo", "td", "to", "tgp"]].rename(
            columns={"periodo": "Periodo", "td": "TD (%)", "to": "TO (%)", "tgp": "TGP (%)"}),
            hide_index=True, width="stretch")
    return series


def _department_chart(controller: DashboardController, filters: DashboardFilters, national_td) -> pd.DataFrame:
    df = controller.by_department(filters)
    if df.empty:
        return df
    st.subheader("Desempleo por departamento")
    td_line = None if filters.has_employment_filters else national_td
    event = st.plotly_chart(charts.department_unemployment(df, td_line, dark=ui.is_dark()), width="stretch",
                            key="g_dptos", on_select="rerun", selection_mode="points")
    points = (event or {}).get("selection", {}).get("points", []) if event else []
    if points:
        dpto = points[0].get("customdata")
        dpto = dpto[0] if isinstance(dpto, list) else dpto
        if dpto and st.session_state.get("f_dptos") != [dpto]:
            st.session_state[_PENDING_DPTO] = dpto
            st.rerun()
    ui.note("Haga clic en una barra para filtrar por ese departamento. "
            f"Se omiten departamentos con menos de {MIN_SAMPLE} encuestados.")
    with st.expander("Ver datos por departamento"):
        st.dataframe(df[["departamento", "td", "to", "tgp", "n"]].rename(columns={
            "departamento": "Departamento", "td": "TD (%)", "to": "TO (%)", "tgp": "TGP (%)", "n": "Encuestados"}),
            hide_index=True, width="stretch")
    return df


def _sex_age_chart(controller: DashboardController, filters: DashboardFilters) -> None:
    df = controller.by_sex_and_age(filters)
    if df.empty:
        return
    st.subheader("Desempleo por sexo y edad")
    st.plotly_chart(charts.unemployment_by_sex_age(df, dark=ui.is_dark()), width="stretch", key="g_sexo_edad")
    with st.expander("Ver datos por sexo y edad"):
        st.dataframe(df[["sexo_nombre", "rango_edad", "td", "n"]].rename(columns={
            "sexo_nombre": "Sexo", "rango_edad": "Rango de edad", "td": "TD (%)", "n": "Encuestados"}),
            hide_index=True, width="stretch")


def _branch_chart(controller: DashboardController, filters: DashboardFilters) -> pd.DataFrame:
    st.subheader("Ocupados por rama de actividad")
    df = controller.employed_by_branch(filters)
    if df.empty:
        st.info("No hay ocupados para la combinación de filtros seleccionada.")
        return df
    st.plotly_chart(charts.employed_by_branch(df, dark=ui.is_dark()), width="stretch", key="g_ramas")
    ui.note("Promedio mensual de ocupados por sección CIIU Rev. 4 y su participación en el total.")
    with st.expander("Ver datos por rama de actividad"):
        table = df.assign(ocupados_mil=df["ocupados"] / 1000)
        st.dataframe(table[["rama_seccion", "rama", "ocupados_mil", "participacion", "n"]].rename(columns={
            "rama_seccion": "Sección", "rama": "Rama de actividad", "ocupados_mil": "Ocupados (miles)",
            "participacion": "Participación (%)", "n": "Encuestados"}),
            hide_index=True, width="stretch",
            column_config={"Ocupados (miles)": st.column_config.NumberColumn(format="%.1f"),
                           "Participación (%)": st.column_config.NumberColumn(format="%.1f")})
    return df


def _income_chart(controller: DashboardController, filters: DashboardFilters) -> None:
    st.subheader("Ingreso laboral según nivel educativo")
    stats = controller.income_by_education(filters)
    if stats.empty:
        st.info("No hay ocupados con ingreso para la combinación de filtros seleccionada.")
        return
    st.plotly_chart(charts.income_by_education(stats, dark=ui.is_dark()), width="stretch", key="g_ingreso_edu")
    ui.note("Cuartiles ponderados por FEX_C18. Los bigotes llegan hasta 1,5 veces el rango intercuartílico; los "
            "valores atípicos se omiten del dibujo, no del cálculo. La línea punteada marca la media.")
    with st.expander("Ver datos de ingreso por nivel educativo"):
        st.dataframe(stats[["grupo", "q1", "mediana", "q3", "media", "n"]].rename(columns={
            "grupo": "Nivel educativo", "q1": "Cuartil 1 ($)", "mediana": "Mediana ($)", "q3": "Cuartil 3 ($)",
            "media": "Media ($)", "n": "Encuestados"}),
            hide_index=True, width="stretch",
            column_config={c: st.column_config.NumberColumn(format="%.0f")
                           for c in ("Cuartil 1 ($)", "Mediana ($)", "Cuartil 3 ($)", "Media ($)")})


def _indicator_table(summary: KpiSummary, extra: dict[str, float | None]) -> pd.DataFrame:
    ind = summary.actual
    solo = summary.solo_ocupados
    rows = {
        "Tasa de desempleo (%)": None if solo else ind.td,
        "Tasa de ocupación (%)": None if solo else ind.to,
        "Tasa global de participación (%)": None if solo else ind.tgp,
        "Ocupados (promedio mensual)": ind.ocupados,
        "Desocupados (promedio mensual)": None if solo else ind.desocupados,
        "Fuera de la fuerza de trabajo (promedio mensual)": None if solo else ind.inactivos,
        **extra,
        "Meses": summary.meses,
        "Encuestados": summary.muestra,
    }
    return pd.DataFrame({"Indicador": list(rows), "Valor": list(rows.values())})


def _export(filters: DashboardFilters, tables: dict[str, tuple[str, pd.DataFrame]]) -> None:
    with st.container(border=True):
        st.subheader("Exportar datos")
        ui.subtitle("Descargue en CSV los datos agregados con los filtros activos. "
                    "Nunca se exportan registros individuales de encuestados.")
        now = datetime.now(LOCAL_TZ)
        cols = st.columns(len(tables))
        for col, (key, (title, df)) in zip(cols, tables.items()):
            col.download_button(
                title, data=export.to_csv(df, title, filters, now), file_name=f"geih_{key}_{now:%Y%m%d_%H%M}.csv",
                mime="text/csv", icon=":material/download:", width="stretch", key=f"exp_{key}",
                disabled=df.empty,
            )


def render(controller: DashboardController, user: User) -> None:
    st.title("Tablero del mercado laboral")
    ui.subtitle("Indicadores del mercado laboral colombiano según la metodología del DANE.")
    years = controller.available_years()
    if not years:
        st.error("No hay datos cargados. Un administrador debe ejecutar el proceso ETL.")
        return
    filters = _filters(years)
    summary = _kpis(controller, filters)
    if summary is None:
        return
    extra = _employment_kpis(controller, filters, summary, user)
    with st.container(border=True):
        st.subheader("Evolución mensual 2022–2025")
        series = _monthly_chart(controller, filters)
    if has_feature(user.rol, Feature.GRAFICA_SEXO_EDAD):
        left, right = st.columns([1.1, 1])
        with left.container(border=True):
            departments = _department_chart(controller, filters, summary.actual.td)
        with right.container(border=True):
            _sex_age_chart(controller, filters)
    else:
        with st.container(border=True):
            departments = _department_chart(controller, filters, summary.actual.td)
    if has_feature(user.rol, Feature.GRAFICA_INGRESO_EDUCACION):
        left, right = st.columns([1.1, 1])
        with left.container(border=True):
            _branch_chart(controller, filters)
        with right.container(border=True):
            _income_chart(controller, filters)
    else:
        with st.container(border=True):
            _branch_chart(controller, filters)
    if has_feature(user.rol, Feature.EXPORTACION):
        _export(filters, {
            "indicadores": ("Indicadores", _indicator_table(summary, extra)),
            "serie_mensual": ("Serie mensual", series),
            "departamentos": ("Por departamento", departments),
        })
