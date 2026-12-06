"""HU 2 (accesos denegados), HU 5 (editar usuarios), HU 8 (calidad por módulo) y HU 9 (bitácora)."""
from datetime import datetime, timezone

import pytest

from geih_bi.controllers.admin import AdminController, ValidationError
from geih_bi.controllers.auth import AuthController
from geih_bi.models.repositories import (
    AccessLogRepository,
    EtlRunRepository,
    QualityRepository,
    UserRepository,
)
from geih_bi.models.user import Role


@pytest.fixture
def admin(mongo_db, fast_hasher):
    return AdminController(UserRepository(mongo_db), QualityRepository(mongo_db), fast_hasher,
                           AccessLogRepository(mongo_db), EtlRunRepository(mongo_db))


@pytest.fixture
def auth(mongo_db, fast_hasher):
    return AuthController(UserRepository(mongo_db), AccessLogRepository(mongo_db), fast_hasher)


@pytest.fixture
def root(admin):
    return admin.create_user("root", "Admin", "secreta123", Role.ADMINISTRADOR)


@pytest.fixture
def ana(admin):
    return admin.create_user("ana", "Ana Gómez", "secreta123", Role.ANALISTA)


# ------------------------------------------------------------------ HU 5
def test_admin_changes_role_and_user_logs_in_with_new_role(admin, auth, root, ana):
    admin.set_role(root, "ana", Role.GERENTE)
    assert auth.login("ana", "secreta123").rol is Role.GERENTE


def test_admin_cannot_change_own_role(admin, root):
    admin.create_user("otro", "Otro", "secreta123", Role.ADMINISTRADOR)
    with pytest.raises(ValidationError, match="propio rol"):
        admin.set_role(root, "root", Role.ANALISTA)


def test_last_active_admin_cannot_lose_admin_role(admin, root, ana, mongo_db):
    # otro administrador inactivo no cuenta para la regla
    admin.create_user("viejo", "Viejo", "secreta123", Role.ADMINISTRADOR)
    UserRepository(mongo_db).update("viejo", activo=False)
    second = admin.create_user("dos", "Dos", "secreta123", Role.ADMINISTRADOR)
    admin.set_role(second, "root", Role.ANALISTA)  # aún queda "dos": se permite
    with pytest.raises(ValidationError, match="al menos un administrador"):
        admin.set_role(ana, "dos", Role.GERENTE)


def test_demoting_an_inactive_admin_is_allowed(admin, root, mongo_db):
    admin.create_user("viejo", "Viejo", "secreta123", Role.ADMINISTRADOR)
    UserRepository(mongo_db).update("viejo", activo=False)
    admin.set_role(root, "viejo", Role.GERENTE)
    assert UserRepository(mongo_db).find("viejo").rol is Role.GERENTE


def test_set_same_role_is_a_no_op(admin, root):
    admin.set_role(root, "root", Role.ADMINISTRADOR)  # no es un cambio de rol: no falla


def test_set_role_unknown_user(admin, root):
    with pytest.raises(ValidationError, match="No existe"):
        admin.set_role(root, "fantasma", Role.GERENTE)


def test_update_user_applies_role_and_state(admin, auth, root, ana, mongo_db):
    admin.update_user(root, "ana", Role.GERENTE, activo=False)
    user = UserRepository(mongo_db).find("ana")
    assert (user.rol, user.activo) == (Role.GERENTE, False)
    assert auth.login("ana", "secreta123") is None


def test_update_user_rejects_self_deactivation(admin, root):
    with pytest.raises(ValidationError, match="propia"):
        admin.update_user(root, "root", Role.ADMINISTRADOR, activo=False)


def test_update_user_unknown(admin, root):
    with pytest.raises(ValidationError, match="No existe"):
        admin.update_user(root, "fantasma", Role.GERENTE, activo=True)


# ------------------------------------------------------------------ HU 8
def test_quality_report_shows_input_rows_of_every_module(admin, mongo_db):
    QualityRepository(mongo_db).replace_all([
        {"periodo": 202501, "archivo": "2025/Enero.zip",
         "filas_entrada": {"caracteristicas": 10, "fuerza_trabajo": 8, "ocupados": 5, "no_ocupados": 3},
         "duplicados_eliminados": {}, "huerfanos": {}, "sin_factor_expansion": 0,
         "valores_anulados": {}, "filas_salida": 10, "td": 11.6, "problemas": []},
    ])
    row = admin.quality_report().iloc[0]
    assert row["Filas entrada (Características)"] == 10
    assert row["Filas entrada (Fuerza de trabajo)"] == 8
    assert row["Filas entrada (Ocupados)"] == 5
    assert row["Filas entrada (No ocupados)"] == 3


# --------------------------------------------------------------- HU 2, 9
def test_denied_access_is_recorded(auth, ana, mongo_db):
    auth.record_denied(ana, "usuarios")
    doc = mongo_db["bitacora_accesos"].find_one({"evento": "acceso_denegado"})
    assert (doc["usuario"], doc["pagina"], doc["exitoso"]) == ("ana", "usuarios", False)


def test_access_log_lists_logins_and_denials_newest_first(admin, auth, ana):
    auth.login("ana", "secreta123")
    auth.login("ana", "mala")
    auth.record_denied(ana, "calidad")
    df = admin.access_log()
    assert list(df.columns) == ["Fecha", "Usuario", "Evento", "Resultado", "Página"]
    assert df["Resultado"].tolist() == ["Denegado", "Fallido", "Exitoso"]
    assert df["Evento"].tolist() == ["Acceso denegado", "Inicio de sesión", "Inicio de sesión"]
    assert df.loc[0, "Página"] == "calidad"


def test_access_log_converts_utc_to_colombia_time(admin, mongo_db):
    mongo_db["bitacora_accesos"].insert_one(
        {"usuario": "ana", "exitoso": True, "fecha": datetime(2026, 12, 1, 15, 0, tzinfo=timezone.utc)})
    df = admin.access_log()
    assert df.loc[0, "Fecha"] == "2026-12-01 10:00:00"
    assert df.loc[0, "Evento"] == "Inicio de sesión"  # documentos anteriores a la HU 2 no tienen "evento"


def test_access_log_names_empty_usernames(admin, auth):
    auth.login("", "")
    assert admin.access_log().loc[0, "Usuario"] == "(vacío)"


def test_etl_runs(admin, mongo_db):
    mongo_db["etl_ejecuciones"].insert_many([
        {"fecha": datetime(2026, 11, 1, 12, 0), "periodos": [202502, 202501], "documentos": 150},
        {"fecha": datetime(2026, 11, 2, 12, 0), "periodos": [], "documentos": 0},
    ])
    df = admin.etl_runs()
    assert df["Periodos"].tolist() == [0, 2]
    assert (df.loc[1, "Desde"], df.loc[1, "Hasta"], df.loc[1, "Documentos"]) == (202501, 202502, 150)


def test_audit_tables_empty_without_data_or_repositories(admin, mongo_db, fast_hasher):
    assert admin.access_log().empty and admin.etl_runs().empty
    bare = AdminController(UserRepository(mongo_db), QualityRepository(mongo_db), fast_hasher)
    assert bare.access_log().empty and bare.etl_runs().empty
