"""Vistas del administrador: usuarios (HU 4, 5), calidad de datos (HU 8) y bitácora (HU 9)."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from geih_bi.controllers.admin import AdminController, ValidationError
from geih_bi.models.user import Role, User
from geih_bi.views import ui


def render_users(controller: AdminController, actor: User) -> None:
    st.title("Gestión de usuarios")
    ui.subtitle("Cree cuentas y asigne el rol que determina el menú de cada usuario.")
    with st.form("nuevo_usuario", clear_on_submit=True):
        st.subheader("Crear usuario")
        cols = st.columns(2)
        username = cols[0].text_input("Usuario", key="nu_usuario")
        nombre = cols[1].text_input("Nombre completo", key="nu_nombre")
        password = cols[0].text_input("Contraseña", type="password", key="nu_clave")
        rol = cols[1].selectbox("Rol", list(Role), format_func=lambda r: r.label, key="nu_rol")
        submitted = st.form_submit_button("Crear usuario", type="primary", icon=":material/person_add:")
    if submitted:
        try:
            user = controller.create_user(username, nombre, password, rol)
            st.success(f"Usuario '{user.username}' creado con rol {user.rol.label}.", icon=":material/check_circle:")
        except ValidationError as exc:
            st.error(str(exc), icon=":material/error:")

    st.subheader("Usuarios registrados")
    users = controller.list_users()
    st.dataframe(
        [{"Usuario": u.username, "Nombre": u.nombre, "Rol": u.rol.label,
          "Estado": "Activo" if u.activo else "Inactivo"} for u in users],
        hide_index=True, width="stretch",
    )
    _edit_user(controller, actor, users)


def _edit_user(controller: AdminController, actor: User, users: list[User]) -> None:
    """Cambiar el rol de un usuario o desactivarlo (HU 5)."""
    if not users:
        return
    st.subheader("Editar usuario")
    by_name = {u.username: u for u in users}
    username = st.selectbox("Usuario a editar", list(by_name), key="eu_usuario",
                            format_func=lambda n: f"{n} · {by_name[n].nombre}")
    target = by_name[username]
    with st.form("editar_usuario"):
        cols = st.columns(2)
        rol = cols[0].selectbox("Rol", list(Role), index=list(Role).index(target.rol),
                                format_func=lambda r: r.label, key=f"eu_rol_{username}")
        activo = cols[1].toggle("Cuenta activa", value=target.activo, key=f"eu_activo_{username}",
                                help="Un usuario inactivo no puede iniciar sesión.")
        submitted = st.form_submit_button("Guardar cambios", icon=":material/save:")
    ui.note("No puede desactivar ni cambiar el rol de su propia cuenta, y el sistema siempre conserva al menos "
            "un administrador activo.")
    if submitted:
        try:
            controller.update_user(actor, username, rol, activo)
        except ValidationError as exc:
            st.error(str(exc), icon=":material/error:")
        else:
            st.success(f"Usuario '{username}' actualizado: {Role(rol).label}, "
                       f"{'activo' if activo else 'inactivo'}.", icon=":material/check_circle:")


def render_quality(controller: AdminController) -> None:
    st.title("Calidad de los datos (ETL)")
    ui.subtitle("Resultado de las reglas de validación aplicadas a cada mes procesado.")
    df = controller.quality_report()
    if df.empty:
        st.info("Aún no hay informe de calidad. Ejecute `python -m geih_bi.etl run`.")
        return
    problems = int((df["Estado"] != "Válido").sum())
    cols = st.columns(3)
    cols[0].metric("Meses cargados", len(df), border=True)
    cols[1].metric("Registros", f"{int(df['Filas salida'].sum()):,}".replace(",", "."), border=True)
    cols[2].metric("Meses con problemas", problems, border=True)
    if problems:
        st.warning("Hay meses que no superan las reglas de validación; revise la columna Problemas.",
                   icon=":material/warning:")
    else:
        st.success("Todos los meses superan las reglas de validación "
                   "(FT = OCI + DSI, ocupados dentro de la PET, un periodo por archivo, TD plausible).",
                   icon=":material/verified:")
    st.dataframe(_highlight_problems(df), hide_index=True, width="stretch",
                 column_config={"TD (%)": st.column_config.NumberColumn(format="%.1f")})
    ui.note("Las filas resaltadas no superan alguna regla de validación.")


def _highlight_problems(df: pd.DataFrame):
    """Resalta los meses con problemas (HU 8) con el color de advertencia del tema."""
    def style(row: pd.Series) -> list[str]:
        bad = row["Estado"] != "Válido"
        return ["background-color: rgba(235, 104, 52, 0.18); font-weight: 600" if bad else ""] * len(row)

    return df.style.apply(style, axis=1)


def render_audit_log(controller: AdminController) -> None:
    """Bitácora de inicios de sesión, accesos denegados y ejecuciones ETL (HU 9)."""
    st.title("Bitácora del sistema")
    ui.subtitle("Inicios de sesión, intentos de acceso a páginas no permitidas y ejecuciones del proceso ETL.")
    access = controller.access_log()
    runs = controller.etl_runs()
    cols = st.columns(3)
    cols[0].metric("Inicios de sesión exitosos", int((access["Resultado"] == "Exitoso").sum()), border=True)
    cols[1].metric("Intentos fallidos o denegados", int(access["Resultado"].isin(["Fallido", "Denegado"]).sum()),
                   border=True)
    cols[2].metric("Ejecuciones ETL", len(runs), border=True)
    ui.note("Fechas en hora de Colombia. Se muestran los 200 eventos de acceso más recientes.")

    with st.container(border=True):
        st.subheader("Accesos")
        if access.empty:
            st.info("Aún no hay accesos registrados.")
        else:
            options = ["Todos", "Exitoso", "Fallido", "Denegado"]
            choice = st.segmented_control("Resultado", options, default="Todos", key="bit_resultado")
            shown = access if choice in (None, "Todos") else access[access["Resultado"] == choice]
            st.dataframe(shown, hide_index=True, width="stretch")
    with st.container(border=True):
        st.subheader("Ejecuciones del proceso ETL")
        if runs.empty:
            st.info("Aún no hay ejecuciones ETL registradas.")
        else:
            st.dataframe(runs, hide_index=True, width="stretch",
                         column_config={"Documentos": st.column_config.NumberColumn(format="localized")})
