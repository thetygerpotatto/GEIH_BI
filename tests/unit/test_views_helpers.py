import pytest

from geih_bi.core.permissions import Feature, Page, can_access, has_feature, pages_for
from geih_bi.models.user import Role
from geih_bi.views.formatting import fmt_int, fmt_pct, fmt_pp, fmt_thousands
from geih_bi.views.session import SESSION_TIMEOUT_SECONDS, is_expired


@pytest.mark.parametrize(
    "role, pages",
    [
        (Role.ADMINISTRADOR, [Page.USUARIOS, Page.CALIDAD, Page.BITACORA]),
        (Role.ANALISTA, [Page.TABLERO, Page.PRONOSTICO, Page.PROYECCIONES]),
        (Role.GERENTE, [Page.TABLERO, Page.PROYECCIONES]),
    ],
)
def test_pages_for_role(role, pages):
    assert pages_for(role) == pages


def test_admin_cannot_access_dashboard_and_gerente_cannot_admin():
    assert not can_access(Role.ADMINISTRADOR, Page.TABLERO)
    assert not can_access(Role.GERENTE, Page.USUARIOS)
    assert not can_access(Role.GERENTE, Page.PRONOSTICO)
    assert not can_access(Role.ANALISTA, Page.BITACORA)


def test_analyst_only_features():
    for feature in (Feature.METRICAS_INGRESO_HORAS, Feature.GRAFICA_INGRESO_EDUCACION, Feature.EXPORTACION):
        assert has_feature(Role.ANALISTA, feature)
        assert not has_feature(Role.GERENTE, feature)
        assert not has_feature(Role.ADMINISTRADOR, feature)


def test_sex_age_chart_only_for_analista():
    assert has_feature(Role.ANALISTA, Feature.GRAFICA_SEXO_EDAD)
    assert not has_feature(Role.GERENTE, Feature.GRAFICA_SEXO_EDAD)


def test_spanish_number_formats():
    assert fmt_pct(10.26) == "10,3 %"
    assert fmt_pct(None) == "—"
    assert fmt_pp(-1.04) == "-1,0 p.p."
    assert fmt_pp(0.5) == "+0,5 p.p."
    assert fmt_pp(None) is None
    assert fmt_thousands(23_456_789) == "23.456,8 mil"
    assert fmt_int(3427494) == "3.427.494"


@pytest.mark.parametrize("last, now, expired", [(None, 100, True), (0, SESSION_TIMEOUT_SECONDS, False),
                                               (0, SESSION_TIMEOUT_SECONDS + 1, True)])
def test_session_expiry(last, now, expired):
    assert is_expired(last, now) is expired


def test_new_number_formats():
    from geih_bi.views.formatting import fmt_gap, fmt_money, fmt_number

    assert fmt_money(1_234_567.8) == "$ 1.234.568"
    assert fmt_money(None) == "—"
    assert fmt_number(44.36, 1, " h") == "44,4 h"
    assert fmt_number(0.6591, 3) == "0,659"
    assert fmt_number(None) == "—"
    assert fmt_gap(2.94) == "+2,9 p.p."
    assert fmt_gap(None) == "—"



def test_negative_variation_starts_with_ascii_minus():
    """D-05: st.metric solo reconoce una variación negativa si el texto empieza por '-' (ASCII)."""
    from geih_bi.views.formatting import fmt_gap

    assert fmt_pp(-1.3) == "-1,3 p.p."
    assert fmt_gap(-2.0) == "-2,0 p.p."
