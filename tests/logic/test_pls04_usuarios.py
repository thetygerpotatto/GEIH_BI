"""PLS-04 – Autenticación y gestión de usuarios (prueba de lógica, caminos básicos).

Rutinas: geih_bi/controllers/auth.py::AuthController.login (HU 1),
         geih_bi/controllers/admin.py::AdminController.create_user (HU 4), set_active (HU 5).
set_active: 3 decisiones → V(G) = 4 caminos básicos.
"""
import pytest

from geih_bi.controllers.admin import AdminController, ValidationError
from geih_bi.controllers.auth import AuthController
from geih_bi.models.repositories import AccessLogRepository, QualityRepository, UserRepository
from geih_bi.models.user import Role, User

CLAVE = "secreta123"


@pytest.fixture
def users(mongo_db):
    return UserRepository(mongo_db)


@pytest.fixture
def admin(mongo_db, users, fast_hasher):
    return AdminController(users, QualityRepository(mongo_db), fast_hasher)


@pytest.fixture
def auth(mongo_db, users, fast_hasher):
    return AuthController(users, AccessLogRepository(mongo_db), fast_hasher)


@pytest.fixture
def ana(admin):
    return admin.create_user("ana", "Ana Gómez", CLAVE, Role.ANALISTA)


@pytest.fixture
def root(admin):
    return admin.create_user("root", "Administradora", CLAVE, Role.ADMINISTRADOR)


def _bitacora(mongo_db):
    return [(d["usuario"], d["exitoso"]) for d in mongo_db["bitacora_accesos"].find()]


# ------------------------------------------------------------------- login
def test_PLS_04_C01_login_exitoso_queda_en_bitacora(auth, ana, mongo_db):
    assert auth.login("ana", CLAVE).username == "ana"
    assert _bitacora(mongo_db) == [("ana", True)]


def test_PLS_04_C02_login_normaliza_el_usuario(auth, ana):
    assert auth.login("  ANA ", CLAVE).username == "ana"


@pytest.mark.parametrize("caso,usuario,clave", [
    ("PLS-04-C03-clave-erronea", "ana", "incorrecta"),
    ("PLS-04-C04-inexistente", "nadie", CLAVE),
    ("PLS-04-C06-vacio", "", ""),
], ids=lambda v: v if str(v).startswith("PLS") else "")
def test_login_fallido_devuelve_none_y_registra(auth, ana, mongo_db, caso, usuario, clave):
    assert auth.login(usuario, clave) is None
    assert _bitacora(mongo_db) == [(usuario, False)]


def test_PLS_04_C05_usuario_inactivo_no_ingresa_aunque_la_clave_sea_correcta(auth, ana, users):
    users.update("ana", activo=False)
    assert auth.login("ana", CLAVE) is None


# ------------------------------------------------------------- create_user
@pytest.mark.parametrize("usuario,valido", [
    ("ab", False), ("abc", True), ("a" * 30, True), ("a" * 31, False),
], ids=["PLS-04-C07-2car", "PLS-04-C07-3car", "PLS-04-C07-30car", "PLS-04-C07-31car"])
def test_PLS_04_C07_longitud_del_usuario(admin, usuario, valido):
    if valido:
        assert admin.create_user(usuario, "Nombre", CLAVE, Role.GERENTE).username == usuario
    else:
        with pytest.raises(ValidationError):
            admin.create_user(usuario, "Nombre", CLAVE, Role.GERENTE)


def test_PLS_04_C08a_mayusculas_se_normalizan(admin):
    assert admin.create_user("Ana", "Ana", CLAVE, Role.GERENTE).username == "ana"


@pytest.mark.parametrize("usuario", ["ñandu", "a-b", "con espacio"], ids=["enie", "guion", "espacio"])
def test_PLS_04_C08b_caracteres_no_permitidos(admin, usuario):
    with pytest.raises(ValidationError):
        admin.create_user(usuario, "Nombre", CLAVE, Role.GERENTE)


@pytest.mark.parametrize("clave,valida", [("1234567", False), ("12345678", True)],
                         ids=["PLS-04-C09-7car", "PLS-04-C09-8car"])
def test_PLS_04_C09_longitud_minima_de_la_clave(admin, clave, valida):
    if valida:
        admin.create_user("gina", "Gina", clave, Role.GERENTE)
    else:
        with pytest.raises(ValidationError, match="al menos 8"):
            admin.create_user("gina", "Gina", clave, Role.GERENTE)


@pytest.mark.parametrize("nombre", ["", "   "], ids=["vacio", "espacios"])
def test_PLS_04_C09b_nombre_obligatorio(admin, nombre):
    with pytest.raises(ValidationError, match="nombre"):
        admin.create_user("gina", nombre, CLAVE, Role.GERENTE)


def test_PLS_04_C10_usuario_duplicado(admin, ana):
    with pytest.raises(ValidationError, match="Ya existe"):
        admin.create_user("ana", "Otra Ana", CLAVE, Role.GERENTE)


# -------------------------------------------------------------- set_active
def test_PLS_04_C11_camino1_no_puede_desactivarse_a_si_mismo(admin, root):
    with pytest.raises(ValidationError, match="propia cuenta"):
        admin.set_active(root, "root", False)


def test_PLS_04_C12_camino2_usuario_inexistente(admin, root):
    with pytest.raises(ValidationError, match="No existe"):
        admin.set_active(root, "fantasma", False)


def test_PLS_04_C13_camino3_no_se_desactiva_al_ultimo_administrador(admin, root):
    # Único camino para llegar aquí: un actor distinto del único admin activo (p. ej. un proceso o script).
    sistema = User("sistema", "Proceso", Role.ADMINISTRADOR, password_hash="x")
    with pytest.raises(ValidationError, match="al menos un administrador"):
        admin.set_active(sistema, "root", False)


def test_PLS_04_C14_camino4_desactivar_un_analista(admin, root, ana, users):
    admin.set_active(root, "ana", False)
    assert users.find("ana").activo is False


def test_PLS_04_C14b_reactivar_un_usuario(admin, root, ana, users):
    users.update("ana", activo=False)
    admin.set_active(root, "ana", True)
    assert users.find("ana").activo is True


@pytest.mark.xfail(strict=True, reason="D-04-1: set_active cuenta mal a un admin que ya estaba inactivo")
def test_PLS_04_C15_desactivar_admin_ya_inactivo_no_es_error(admin, root, users):
    """Desactivar a un admin que ya está inactivo no cambia nada: no debería exigir otro admin activo."""
    admin.create_user("admin2", "Segundo admin", CLAVE, Role.ADMINISTRADOR)
    users.update("admin2", activo=False)
    admin.set_active(root, "admin2", False)
    assert users.find("admin2").activo is False
