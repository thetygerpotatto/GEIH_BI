"""Punto de entrada de la interfaz: autenticación y menú según el rol (HU 1–3).

Todas las páginas se registran en ``st.navigation`` para que cualquier URL resuelva; el menú lateral
solo enlaza las del rol y una página no permitida muestra "Acceso denegado" y registra el intento.
"""
from __future__ import annotations

import streamlit as st

from geih_bi.context import AppContext, build_context
from geih_bi.core.permissions import Page, can_access, pages_for
from geih_bi.models.user import User
from geih_bi.views import admin, dashboard, forecast, login, session, ui

PAGE_TITLES = {
    Page.TABLERO: "Tablero",
    Page.PRONOSTICO: "Pronóstico y modelos",
    Page.PROYECCIONES: "Proyecciones",
    Page.USUARIOS: "Usuarios",
    Page.CALIDAD: "Calidad de datos",
    Page.BITACORA: "Bitácora",
}
PAGE_ICONS = {
    Page.TABLERO: ":material/monitoring:",
    Page.PRONOSTICO: ":material/query_stats:",
    Page.PROYECCIONES: ":material/insights:",
    Page.USUARIOS: ":material/group:",
    Page.CALIDAD: ":material/fact_check:",
    Page.BITACORA: ":material/history:",
}
_DENIED_LOGGED = "accesos_denegados_registrados"
LOGIN_PATH = "ingresar"
ROLE_COLORS = {"administrador": "violet", "analista": "blue", "gerente": "green"}


@st.cache_resource
def get_context() -> AppContext:
    return build_context()


def render_denied(ctx: AppContext, user: User, page: Page) -> None:
    """Página no permitida para el rol (HU 2): se registra una vez por sesión y página."""
    logged: set[str] = st.session_state.setdefault(_DENIED_LOGGED, set())
    if page.value not in logged:
        ctx.auth.record_denied(user, page.value)
        logged.add(page.value)
    st.title("Acceso denegado")
    st.error(f"Su rol ({user.rol.label}) no tiene permiso para abrir «{PAGE_TITLES[page]}». "
             "El intento quedó registrado en la bitácora.", icon=":material/block:")
    ui.note("Use el menú lateral para ir a las páginas de su rol.")


def _page(page: Page, ctx: AppContext, user: User, default: bool = False) -> st.Page:
    renderers = {
        Page.TABLERO: lambda: dashboard.render(ctx.dashboard, user),
        Page.PRONOSTICO: lambda: forecast.render_forecast(ctx.forecast),
        Page.PROYECCIONES: lambda: forecast.render_projections(ctx.forecast),
        Page.USUARIOS: lambda: admin.render_users(ctx.admin, user),
        Page.CALIDAD: lambda: admin.render_quality(ctx.admin),
        Page.BITACORA: lambda: admin.render_audit_log(ctx.admin),
    }
    renderer = renderers[page] if can_access(user.rol, page) else (lambda: render_denied(ctx, user, page))
    return st.Page(renderer, title=PAGE_TITLES[page], url_path=page.value, icon=PAGE_ICONS[page], default=default)


def run() -> None:
    st.set_page_config(page_title="GEIH BI", page_icon=":material/work:", layout="wide")
    ctx = get_context()
    user = session.current_user()
    if user is None:
        # Todas las URL muestran el inicio de sesión sin cambiar de dirección: así, tras ingresar, el usuario
        # llega a la página que pidió (o a "Acceso denegado", que queda en la bitácora, si no es de su rol).
        # La raíz ("/") es una página propia del inicio de sesión: al ingresar no corresponde a ninguna página
        # registrada y Streamlit abre la página inicial del rol.
        show_login = lambda: login.render(ctx.auth)  # noqa: E731
        pages = [st.Page(show_login, title="Iniciar sesión", url_path=LOGIN_PATH, default=True)]
        pages += [st.Page(show_login, title="Iniciar sesión", url_path=p.value) for p in Page]
        st.navigation(pages, position="hidden").run()
        return

    allowed = pages_for(user.rol)
    menu = [_page(p, ctx, user, default=i == 0) for i, p in enumerate(allowed)]
    others = [_page(p, ctx, user) for p in Page if p not in allowed]
    navigation = st.navigation(menu + others, position="hidden")
    with st.sidebar:
        st.markdown("### GEIH BI")
        ui.subtitle("Mercado laboral colombiano")
        for page in menu:
            st.page_link(page)
        st.divider()
        st.markdown(f"**{user.nombre}**")
        st.badge(user.rol.label, icon=":material/badge:", color=ROLE_COLORS.get(user.rol.value, "gray"))
        st.button("Cerrar sesión", on_click=session.logout, width="stretch", icon=":material/logout:")
        ui.note("Fuente: DANE, GEIH Marco 2018.")
    navigation.run()
