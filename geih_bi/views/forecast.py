"""Vistas de estadística probabilística: pronóstico y modelos (HU 26–28) y proyecciones (HU 29)."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from geih_bi.controllers.forecast import MIN_AGE, ForecastController, InsufficientData
from geih_bi.etl import catalogs
from geih_bi.views import charts, ui
from geih_bi.views.formatting import fmt_number, fmt_pct, fmt_pp

GRUPOS_EDUCATIVOS = [g for g in catalogs.GRUPO_EDUCATIVO if g != "sin_informacion"]


def _month(date) -> str:
    date = pd.Timestamp(date)
    return f"{catalogs.MESES[date.month]} {date.year}"


def _period(periodo: int) -> str:
    return f"{catalogs.MESES[periodo % 100]} {periodo // 100}"


def _load(compute, spinner: str):
    try:
        with st.spinner(spinner):
            return compute()
    except InsufficientData as exc:
        st.info(str(exc), icon=":material/info:")
        return None


# ------------------------------------------------------------------ HU 26
def _forecast_section(controller: ForecastController) -> None:
    result = _load(controller.forecast, "Entrenando y evaluando los modelos…")
    if result is None:
        return
    with st.container(border=True):
        st.subheader(f"Pronóstico de la tasa de desempleo nacional ({controller.horizon} meses)")
        first, last = result.proximo_mes, result.ultimo_mes
        cols = st.columns(3)
        cols[0].metric(f"TD proyectada · {_month(first['fecha'])}", fmt_pct(first["td"]), border=True,
                       help=f"Intervalo del 95 %: {fmt_pct(first['inferior'])} a {fmt_pct(first['superior'])}.")
        cols[1].metric(f"TD proyectada · {_month(last['fecha'])}", fmt_pct(last["td"]), border=True,
                       help=f"Intervalo del 95 %: {fmt_pct(last['inferior'])} a {fmt_pct(last['superior'])}.")
        cols[2].metric(f"Última TD observada · {_month(result.historia.index[-1])}",
                       fmt_pct(float(result.historia.iloc[-1])), border=True)
        st.plotly_chart(charts.forecast(result.historia, result.pronostico, dark=ui.is_dark()), width="stretch",
                        key="g_pronostico")
        native = result.modelo == "SARIMA"
        ui.note(f"Modelo: {result.modelo} (el de menor MAE en la validación). "
                + ("Banda: intervalo de confianza del 95 % del propio modelo. " if native else
                   "Banda: ±1,96 × RMSE de la validación × √horizonte. ")
                + "El modelo se entrena solo con meses anteriores al periodo pronosticado.")
        with st.expander("Ver datos del pronóstico"):
            st.dataframe(result.pronostico.assign(Mes=result.pronostico["fecha"].map(_month))[
                ["Mes", "td", "inferior", "superior"]].rename(columns={
                    "td": "TD proyectada (%)", "inferior": "Límite inferior (%)", "superior": "Límite superior (%)"}),
                hide_index=True, width="stretch")


# ------------------------------------------------------------------ HU 27
def _evaluation_section(controller: ForecastController) -> None:
    evaluation = _load(controller.evaluation, "Evaluando los modelos…")
    if evaluation is None:
        return
    with st.container(border=True):
        st.subheader("Evaluación de los modelos predictivos")
        ui.subtitle(f"Validación walk-forward sobre los últimos {controller.test_size} meses: cada mes se "
                    "pronostica reentrenando el modelo solo con los meses anteriores.")
        best = evaluation.metrics.iloc[0]
        cols = st.columns(3)
        cols[0].metric("MAE del mejor modelo", fmt_number(best["mae"], 2, " p.p."), border=True,
                       help="Error absoluto medio, en puntos porcentuales de TD.")
        cols[1].metric("RMSE del mejor modelo", fmt_number(best["rmse"], 2, " p.p."), border=True,
                       help="Raíz del error cuadrático medio; penaliza más los errores grandes.")
        cols[2].metric("MAPE del mejor modelo", fmt_number(best["mape"], 1, " %"), border=True,
                       help="Error porcentual absoluto medio respecto a la TD real.")
        if evaluation.beats_baseline:
            st.success(f"Mejor modelo: **{evaluation.best}**. Supera a la línea base estacional.",
                       icon=":material/verified:")
        else:
            st.warning(f"Mejor modelo: **{evaluation.best}**. Ningún modelo supera a la línea base estacional.",
                       icon=":material/warning:")
        table = evaluation.metrics.assign(
            Mejor=evaluation.metrics["modelo"].eq(evaluation.best).map({True: "Sí", False: ""}))
        st.dataframe(table.rename(columns={"modelo": "Modelo", "mae": "MAE (p.p.)", "rmse": "RMSE (p.p.)",
                                           "mape": "MAPE (%)"}),
                     hide_index=True, width="stretch",
                     column_config={c: st.column_config.NumberColumn(format="%.3f")
                                    for c in ("MAE (p.p.)", "RMSE (p.p.)", "MAPE (%)")})
        models = list(evaluation.metrics["modelo"])
        model = st.selectbox("Modelo a comparar con los valores reales", models, index=0, key="eval_modelo")
        st.markdown(f"**Valores reales frente a predichos · {model}**")
        st.plotly_chart(charts.actual_vs_predicted(evaluation.predictions, model, dark=ui.is_dark()),
                        width="stretch", key="g_real_predicho")
        with st.expander("Ver valores reales y predichos"):
            preds = evaluation.predictions
            st.dataframe(preds.assign(Mes=preds["fecha"].map(_month)).drop(columns="fecha")
                         .rename(columns={"real": "Real (%)"}).set_index("Mes").reset_index(),
                         hide_index=True, width="stretch")


# ------------------------------------------------------------------ HU 28
def _classifier_section(controller: ForecastController) -> None:
    result = _load(controller.risk_model, "Entrenando el clasificador…")
    if result is None:
        return
    with st.container(border=True):
        st.subheader("Probabilidad de desempleo según el perfil")
        train_from, train_to = result.periodos_entrenamiento
        test_from, test_to = result.periodos_prueba
        ui.subtitle(f"Regresión logística ponderada sobre la fuerza de trabajo. Entrenada con "
                    f"{_period(train_from)}–{_period(train_to)} y evaluada con {_period(test_from)}–{_period(test_to)}.")
        left, right = st.columns([1, 1.1])
        with left.form("perfil"):
            st.markdown("**Perfil**")
            sexo = st.selectbox("Sexo", list(catalogs.SEXO), format_func=catalogs.SEXO.get, key="p_sexo")
            edad = st.number_input("Edad", min_value=MIN_AGE, max_value=100, value=25, step=1, key="p_edad")
            grupo = st.selectbox("Nivel educativo", GRUPOS_EDUCATIVOS, index=GRUPOS_EDUCATIVOS.index("media"),
                                 format_func=catalogs.GRUPO_EDUCATIVO.get, key="p_educacion")
            dpto = st.selectbox("Departamento", list(catalogs.DEPARTAMENTOS), format_func=catalogs.DEPARTAMENTOS.get,
                                index=list(catalogs.DEPARTAMENTOS).index("11"), key="p_dpto")
            clase = st.selectbox("Zona", list(catalogs.CLASE), format_func=catalogs.CLASE.get, key="p_clase")
            submitted = st.form_submit_button("Calcular probabilidad", type="primary", icon=":material/calculate:")
        with right:
            cols = st.columns(2)
            cols[0].metric("AUC (prueba)", fmt_number(result.auc, 3), border=True,
                           help="Área bajo la curva ROC en los meses de prueba, ponderada por FEX_C18. "
                                "0,5 = azar; 1 = clasificación perfecta.")
            cols[1].metric("TD de referencia", fmt_pct(result.td_entrenamiento), border=True,
                           help="Tasa de desempleo de los meses de entrenamiento: la probabilidad media.")
            if submitted or "p_resultado" in st.session_state:
                try:
                    prob = controller.unemployment_probability(sexo, int(edad), grupo, dpto, clase) * 100
                except ValueError as exc:
                    st.error(str(exc), icon=":material/error:")
                else:
                    st.session_state["p_resultado"] = prob
                    st.metric("Probabilidad de estar desempleado", fmt_pct(prob),
                              fmt_pp(prob - result.td_entrenamiento), delta_color="inverse", border=True,
                              help="Para una persona de la fuerza de trabajo con este perfil. La variación compara "
                                   "con la TD de referencia.")
            else:
                ui.note("Complete el perfil y pulse «Calcular probabilidad».")
        st.markdown("**Importancia de las variables**")
        st.plotly_chart(charts.feature_importance(result.importance, dark=ui.is_dark()), width="stretch",
                        key="g_importancia")
        ui.note("Caída del AUC de prueba al reentrenar el modelo sin cada variable: cuanto mayor, más aporta.")
        with st.expander("Ver importancia de las variables"):
            st.dataframe(result.importance[["nombre", "importancia"]].rename(
                columns={"nombre": "Variable", "importancia": "Caída del AUC"}),
                hide_index=True, width="stretch",
                column_config={"Caída del AUC": st.column_config.NumberColumn(format="%.4f")})


def render_forecast(controller: ForecastController) -> None:
    st.title("Pronóstico y modelos predictivos")
    ui.subtitle("Proyección de la tasa de desempleo nacional, evaluación de los modelos y riesgo de desempleo por perfil.")
    _forecast_section(controller)
    _evaluation_section(controller)
    _classifier_section(controller)


# ------------------------------------------------------------------ HU 29
def render_projections(controller: ForecastController) -> None:
    st.title("Resumen ejecutivo de proyecciones")
    ui.subtitle("Escenarios de la tasa de desempleo nacional para los próximos meses.")
    summary = _load(controller.executive_summary, "Calculando las proyecciones…")
    if summary is None:
        return
    result = controller.forecast()
    icon = {"aumento": ":material/trending_up:", "disminucion": ":material/trending_down:"}.get(
        summary.tendencia, ":material/trending_flat:")
    st.info(summary.texto, icon=icon)
    scenarios = summary.escenarios
    last = scenarios.iloc[-1]
    cols = st.columns(3)
    horizon = _month(last["fecha"])
    cols[0].metric(f"Escenario optimista · {horizon}", fmt_pct(last["optimista"]), border=True,
                   help="Límite inferior del intervalo de confianza del 95 %.")
    cols[1].metric(f"Escenario base · {horizon}", fmt_pct(last["base"]), border=True,
                   help="Pronóstico del modelo con mejor desempeño en la validación.")
    cols[2].metric(f"Escenario pesimista · {horizon}", fmt_pct(last["pesimista"]), border=True,
                   help="Límite superior del intervalo de confianza del 95 %.")
    with st.container(border=True):
        st.subheader("Escenarios mes a mes")
        recent = result.historia.iloc[-24:]
        st.plotly_chart(charts.forecast(recent, result.pronostico, dark=ui.is_dark()), width="stretch",
                        key="g_escenarios")
        ui.note(f"Última TD observada: {fmt_pct(summary.td_actual)} ({_month(summary.fecha_actual)}). "
                f"Modelo: {summary.modelo}. La banda va del escenario optimista al pesimista.")
        with st.expander("Ver escenarios"):
            st.dataframe(scenarios.assign(Mes=scenarios["fecha"].map(_month))[
                ["Mes", "optimista", "base", "pesimista"]].rename(columns={
                    "optimista": "Optimista (%)", "base": "Base (%)", "pesimista": "Pesimista (%)"}),
                hide_index=True, width="stretch",
                column_config={c: st.column_config.NumberColumn(format="%.1f")
                               for c in ("Optimista (%)", "Base (%)", "Pesimista (%)")})
