"""Control de acceso por rol: qué páginas y qué componentes ve cada usuario."""
from __future__ import annotations

from enum import Enum

from geih_bi.models.user import Role


class Page(str, Enum):
    TABLERO = "tablero"
    PRONOSTICO = "pronostico"
    PROYECCIONES = "proyecciones"
    USUARIOS = "usuarios"
    CALIDAD = "calidad"
    BITACORA = "bitacora"


class Feature(str, Enum):
    GRAFICA_SEXO_EDAD = "grafica_sexo_edad"                  # HU 23
    METRICAS_INGRESO_HORAS = "metricas_ingreso_horas"        # HU 12, 14
    GRAFICA_INGRESO_EDUCACION = "grafica_ingreso_educacion"  # HU 25
    EXPORTACION = "exportacion"                              # HU 30


# Matriz de acceso de HISTORIAS_DE_USUARIO.md; la primera página de cada rol es la inicial
ROLE_PAGES: dict[Role, list[Page]] = {
    Role.ADMINISTRADOR: [Page.USUARIOS, Page.CALIDAD, Page.BITACORA],
    Role.ANALISTA: [Page.TABLERO, Page.PRONOSTICO, Page.PROYECCIONES],
    Role.GERENTE: [Page.TABLERO, Page.PROYECCIONES],
}

FEATURE_ROLES: dict[Feature, set[Role]] = {
    Feature.GRAFICA_SEXO_EDAD: {Role.ANALISTA},
    Feature.METRICAS_INGRESO_HORAS: {Role.ANALISTA},
    Feature.GRAFICA_INGRESO_EDUCACION: {Role.ANALISTA},
    Feature.EXPORTACION: {Role.ANALISTA},
}


def pages_for(role: Role) -> list[Page]:
    return list(ROLE_PAGES[role])


def can_access(role: Role, page: Page) -> bool:
    return page in ROLE_PAGES[role]


def has_feature(role: Role, feature: Feature) -> bool:
    return role in FEATURE_ROLES[feature]
