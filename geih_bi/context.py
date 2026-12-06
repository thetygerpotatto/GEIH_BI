"""Raíz de composición: construye repositorios y controladores a partir de la conexión."""
from __future__ import annotations

from dataclasses import dataclass

from pymongo.database import Database

from geih_bi.controllers.admin import AdminController
from geih_bi.controllers.auth import AuthController
from geih_bi.controllers.dashboard import DashboardController
from geih_bi.controllers.forecast import ForecastController
from geih_bi.core.db import MongoConnection
from geih_bi.core.security import PasswordHasher
from geih_bi.models.repositories import (
    AccessLogRepository,
    CubeRepository,
    EtlRunRepository,
    FactRepository,
    QualityRepository,
    UserRepository,
)


@dataclass(frozen=True)
class AppContext:
    auth: AuthController
    admin: AdminController
    dashboard: DashboardController
    forecast: ForecastController


def build_context(db: Database | None = None, hasher: PasswordHasher | None = None) -> AppContext:
    db = db if db is not None else MongoConnection.get_instance().db
    hasher = hasher or PasswordHasher()
    users = UserRepository(db)
    access_log = AccessLogRepository(db)
    cube = CubeRepository(db)
    return AppContext(
        auth=AuthController(users, access_log, hasher),
        admin=AdminController(users, QualityRepository(db), hasher, access_log, EtlRunRepository(db)),
        dashboard=DashboardController(cube, FactRepository(db)),
        forecast=ForecastController(cube),
    )
