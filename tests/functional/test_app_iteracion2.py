"""Pruebas funcionales de la iteración 2 (HU 2, 5, 9, 12–15, 19, 26–30) con streamlit.testing."""
from pathlib import Path

import numpy as np
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest
from streamlit.util import calc_hash

from geih_bi.context import build_context
from geih_bi.models.user import Role
from tests.conftest import cube_doc
from tests.unit.test_dashboard_iteracion2 import PEOPLE

APP = str(Path(__file__).resolve().parents[2] / "app.py")


def _app(db, hasher, monkeypatch):
    ctx = build_context(db=db, hasher=hasher)
    for username, rol in (("admin", Role.ADMINISTRADOR), ("ana", Role.ANALISTA), ("gina", Role.GERENTE)):
        ctx.admin.create_user(username, username.capitalize(), "secreta123", rol)
    monkeypatch.setattr("geih_bi.views.main.build_context", lambda: ctx)
    st.cache_resource.clear()
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    return at


@pytest.fixture
def app(seeded_db, fast_hasher, monkeypatch):
    at = _app(seeded_db, fast_hasher, monkeypatch)
    yield at
    st.cache_resource.clear()


@pytest.fixture
def app_48(mongo_db, fast_hasher, monkeypatch):
    """Cubo con 48 meses para que los modelos predictivos puedan entrenarse."""
    docs = []
    for t in range(48):
        periodo = (2022 + t // 12) * 100 + t % 12 + 1
        td = 12 - 0.06 * t + 1.5 * np.cos(2 * np.pi * t / 12)
        for sexo, factor in ((1, 0.8), (2, 1.2)):
            dsi = 6.0 * td * factor
            docs.append(cube_doc(periodo, sexo=sexo, ft=600.0, dsi=dsi, oci=600.0 - dsi))
    mongo_db["cubo_mensual"].insert_many(docs)
    at = _app(mongo_db, fast_hasher, monkeypatch)
    yield at
    st.cache_resource.clear()


def _login(at, username, password="secreta123"):
    at.text_input(key="login_usuario").input(username)
    at.text_input(key="login_clave").input(password)
    at.button[0].click()
    at.run()
    return at


def _open(at, url_path):
    """Abre una página por su URL, como si el usuario la escribiera en el navegador.

    ``AppTest.switch_page`` solo acepta archivos; las páginas de ``st.navigation`` definidas con
    funciones se identifican por el hash de su ``url_path``.
    """
    at._page_hash = calc_hash(url_path)
    at.run()
    return at


def _metric(at, label):
    return next(m for m in at.metric if m.label == label)


# --------------------------------------------------------------- HU 2
def test_menu_only_links_role_pages(app):
    _login(app, "gina")
    links = [link.label for link in app.get("page_link")]
    assert links == ["Tablero", "Proyecciones"]


def test_forbidden_page_is_denied_and_logged(app, seeded_db):
    _login(app, "ana")
    _open(app, "usuarios")
    assert not app.exception
    assert app.title[0].value == "Acceso denegado"
    assert "Gestión de usuarios" not in [t.value for t in app.title]
    log = seeded_db["bitacora_accesos"].find_one({"evento": "acceso_denegado"})
    assert (log["usuario"], log["pagina"]) == ("ana", "usuarios")
    _open(app, "usuarios")  # repetir en la misma sesión no duplica el registro
    assert seeded_db["bitacora_accesos"].count_documents({"evento": "acceso_denegado"}) == 1


def test_forbidden_url_requested_before_login_is_denied_after_login(app, seeded_db):
    _open(app, "usuarios")  # el usuario escribe /usuarios sin sesión
    assert app.title[0].value == "GEIH BI"  # primero debe iniciar sesión
    _login(app, "ana")
    assert app.title[0].value == "Acceso denegado"
    assert seeded_db["bitacora_accesos"].count_documents({"evento": "acceso_denegado", "usuario": "ana"}) == 1


def test_allowed_url_requested_before_login_opens_after_login(app):
    _open(app, "proyecciones")
    _login(app, "gina")
    assert app.title[0].value == "Resumen ejecutivo de proyecciones"


# ------------------------------------------------------------ HU 5, 9
def test_admin_edits_role_of_a_user(app, seeded_db):
    _login(app, "admin")
    app.selectbox(key="eu_usuario").set_value("ana").run()
    app.selectbox(key="eu_rol_ana").set_value(Role.GERENTE)
    next(b for b in app.button if b.label == "Guardar cambios").click().run()
    assert not app.exception
    assert "actualizado" in app.success[0].value
    assert seeded_db["usuarios"].find_one({"_id": "ana"})["rol"] == "gerente"


def test_admin_cannot_deactivate_self_from_the_form(app):
    _login(app, "admin")
    app.selectbox(key="eu_usuario").set_value("admin").run()
    app.toggle(key="eu_activo_admin").set_value(False)
    next(b for b in app.button if b.label == "Guardar cambios").click().run()
    assert "propia" in app.error[0].value


def test_admin_sees_audit_log(app):
    _login(app, "ana", "mala")
    _login(app, "admin")
    _open(app, "bitacora")
    assert not app.exception
    assert app.title[0].value == "Bitácora del sistema"
    assert _metric(app, "Intentos fallidos o denegados").value == "1"


# ------------------------------------------------------ HU 12–15, 19, 30
def test_analyst_sees_employment_metrics_and_export(app):
    _login(app, "ana")
    labels = [m.label for m in app.metric]
    for label in ("Ingreso laboral promedio", "Ingreso laboral mediano", "Tasa de informalidad (proxy)",
                  "Horas semanales promedio", "Semanas buscando empleo", "Brecha de género en la TD"):
        assert label in labels
    # 2025, todos los departamentos: mujeres 72/600 = 12 %, hombres (48 + 30)/1200 = 6,5 %
    assert _metric(app, "Brecha de género en la TD").value == "+5,5 p.p."
    exports = [b for b in app.get("download_button")]
    assert len(exports) == 3


def test_gerente_has_no_export(app):
    _login(app, "gina")
    assert app.get("download_button") == []


def test_employment_filter_marks_rates_as_not_applicable(app, seeded_db):
    seeded_db["personas_mes"].insert_many([dict(p) for p in PEOPLE])
    _login(app, "ana")
    app.multiselect(key="f_ramas").set_value(["G"]).run()
    assert not app.exception
    assert _metric(app, "Tasa de desempleo (TD)").value == "No aplica"
    assert _metric(app, "Ocupados").value == "0,3 mil"  # 100 + 200 ocupados del comercio en 2025


def test_clear_filters_resets_the_ten_filters(app):
    _login(app, "ana")
    app.multiselect(key="f_ramas").set_value(["G"]).run()
    app.multiselect(key="f_sexos").set_value([2]).run()
    next(b for b in app.button if b.label == "Limpiar filtros").click().run()
    assert app.multiselect(key="f_ramas").value == [] and app.multiselect(key="f_sexos").value == []


# ------------------------------------------------------------ HU 26–29
def test_forecast_page_without_enough_data_explains_why(app):
    _login(app, "ana")
    _open(app, "pronostico")
    assert not app.exception
    assert "al menos" in app.info[0].value


def test_forecast_page_with_48_months(app_48):
    _login(app_48, "ana")
    _open(app_48, "pronostico")
    assert not app_48.exception
    labels = [m.label for m in app_48.metric]
    assert "TD proyectada · Enero 2026" in labels and "TD proyectada · Junio 2026" in labels
    assert {"MAE del mejor modelo", "RMSE del mejor modelo", "MAPE del mejor modelo", "AUC (prueba)"} <= set(labels)
    app_48.button(key="FormSubmitter:perfil-Calcular probabilidad").click().run()
    assert "Probabilidad de estar desempleado" in [m.label for m in app_48.metric]


def test_gerente_sees_executive_summary(app_48):
    _login(app_48, "gina")
    _open(app_48, "proyecciones")
    assert not app_48.exception
    assert app_48.title[0].value == "Resumen ejecutivo de proyecciones"
    assert "Se espera que el desempleo" in app_48.info[0].value
    labels = [m.label for m in app_48.metric]
    assert any(label.startswith("Escenario optimista") for label in labels)


def test_gerente_cannot_open_forecast_models(app_48):
    _login(app_48, "gina")
    _open(app_48, "pronostico")
    assert app_48.title[0].value == "Acceso denegado"
