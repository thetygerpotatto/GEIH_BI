"""Controlador de administración: usuarios (HU 4, 5), calidad de datos (HU 8) y bitácora (HU 9)."""
from __future__ import annotations

import re

import pandas as pd

from geih_bi.core.security import PasswordHasher
from geih_bi.models.repositories import (
    DENIED_EVENT,
    AccessLogRepository,
    EtlRunRepository,
    QualityRepository,
    UserAlreadyExists,
    UserRepository,
)
from geih_bi.models.user import Role, User

USERNAME_PATTERN = re.compile(r"^[a-z0-9_.]{3,30}$")
MIN_PASSWORD = 8
LOCAL_TZ = "America/Bogota"
QUALITY_MODULES = {
    "caracteristicas": "Características",
    "fuerza_trabajo": "Fuerza de trabajo",
    "ocupados": "Ocupados",
    "no_ocupados": "No ocupados",
}


def _local_time(dates: list) -> pd.Series:
    """Fechas guardadas en UTC (MongoDB las devuelve sin zona) a hora de Colombia, como texto."""
    series = pd.to_datetime(pd.Series(dates, dtype="object"), utc=True)
    return series.dt.tz_convert(LOCAL_TZ).dt.strftime("%Y-%m-%d %H:%M:%S")


class ValidationError(Exception):
    """Error de validación con un mensaje apto para mostrar al usuario."""


class AdminController:
    def __init__(self, users: UserRepository, quality: QualityRepository, hasher: PasswordHasher,
                 access_log: AccessLogRepository | None = None, etl_runs: EtlRunRepository | None = None) -> None:
        self._users = users
        self._quality = quality
        self._hasher = hasher
        self._access_log = access_log
        self._etl_runs = etl_runs

    # ------------------------------------------------------------- usuarios
    def create_user(self, username: str, nombre: str, password: str, rol: Role) -> User:
        username = (username or "").strip().lower()
        nombre = (nombre or "").strip()
        if not USERNAME_PATTERN.match(username):
            raise ValidationError("El usuario debe tener 3 a 30 caracteres: letras minúsculas, números, '.' o '_'.")
        if not nombre:
            raise ValidationError("El nombre es obligatorio.")
        if len(password or "") < MIN_PASSWORD:
            raise ValidationError(f"La contraseña debe tener al menos {MIN_PASSWORD} caracteres.")
        user = User(username=username, nombre=nombre, rol=Role(rol), password_hash=self._hasher.hash(password))
        try:
            self._users.create(user)
        except UserAlreadyExists:
            raise ValidationError(f"Ya existe un usuario '{username}'.") from None
        return user

    def list_users(self) -> list[User]:
        return self._users.list()

    def set_active(self, actor: User, username: str, activo: bool) -> None:
        if not activo and username == actor.username:
            raise ValidationError("No puede desactivar su propia cuenta.")
        target = self._users.find(username)
        if target is None:
            raise ValidationError(f"No existe el usuario '{username}'.")
        # D-04-1: un administrador que ya estaba inactivo no cuenta entre los activos.
        if (not activo and target.rol is Role.ADMINISTRADOR and target.activo
                and self._users.count_active_admins() <= 1):
            raise ValidationError("El sistema debe conservar al menos un administrador activo.")
        self._users.update(username, activo=activo)

    def set_role(self, actor: User, username: str, rol: Role) -> None:
        """Cambia el rol de un usuario sin dejar el sistema sin administradores (HU 5)."""
        rol = Role(rol)
        target = self._users.find(username)
        if target is None:
            raise ValidationError(f"No existe el usuario '{username}'.")
        if target.rol is rol:
            return
        if username == actor.username:
            raise ValidationError("No puede cambiar su propio rol.")
        if target.rol is Role.ADMINISTRADOR and target.activo and self._users.count_active_admins() <= 1:
            raise ValidationError("El sistema debe conservar al menos un administrador activo.")
        self._users.update(username, rol=rol)

    def update_user(self, actor: User, username: str, rol: Role, activo: bool) -> None:
        """Aplica rol y estado desde el formulario de edición; valida ambos antes de guardar."""
        target = self._users.find(username)
        if target is None:
            raise ValidationError(f"No existe el usuario '{username}'.")
        if target.activo != activo:
            self.set_active(actor, username, activo)
        self.set_role(actor, username, rol)

    # ---------------------------------------------------- calidad de datos
    def quality_report(self) -> pd.DataFrame:
        rows = self._quality.list()
        if not rows:
            return pd.DataFrame()
        df = pd.DataFrame(
            {
                "Periodo": [r["periodo"] for r in rows],
                "Archivo": [r["archivo"] for r in rows],
                **{f"Filas entrada ({label})": [r["filas_entrada"].get(module, 0) for r in rows]
                   for module, label in QUALITY_MODULES.items()},
                "Duplicados": [sum(r["duplicados_eliminados"].values()) for r in rows],
                "Huérfanos": [sum(r["huerfanos"].values()) for r in rows],
                "Sin factor expansión": [r["sin_factor_expansion"] for r in rows],
                "Valores anulados": [sum(r["valores_anulados"].values()) for r in rows],
                "Filas salida": [r["filas_salida"] for r in rows],
                "TD (%)": [r["td"] for r in rows],
                "Problemas": ["; ".join(r["problemas"]) for r in rows],
            }
        )
        df["Estado"] = df["Problemas"].map(lambda p: "Con problemas" if p else "Válido")
        return df

    # ------------------------------------------------------------ bitácora
    def access_log(self, limit: int = 200) -> pd.DataFrame:
        """Inicios de sesión y accesos denegados, del más reciente al más antiguo (HU 9)."""
        columns = ["Fecha", "Usuario", "Evento", "Resultado", "Página"]
        rows = self._access_log.recent(limit) if self._access_log else []
        if not rows:
            return pd.DataFrame(columns=columns)
        denied = [r.get("evento") == DENIED_EVENT for r in rows]
        return pd.DataFrame({
            "Fecha": _local_time([r["fecha"] for r in rows]),
            "Usuario": [r.get("usuario") or "(vacío)" for r in rows],
            "Evento": ["Acceso denegado" if d else "Inicio de sesión" for d in denied],
            "Resultado": ["Denegado" if d else ("Exitoso" if r.get("exitoso") else "Fallido")
                          for d, r in zip(denied, rows)],
            "Página": [r.get("pagina", "") for r in rows],
        })

    def etl_runs(self, limit: int = 50) -> pd.DataFrame:
        """Ejecuciones de la carga ETL: fecha, periodos y documentos (HU 9)."""
        columns = ["Fecha", "Periodos", "Desde", "Hasta", "Documentos"]
        rows = self._etl_runs.recent(limit) if self._etl_runs else []
        if not rows:
            return pd.DataFrame(columns=columns)
        periods = [sorted(r.get("periodos") or []) for r in rows]
        return pd.DataFrame({
            "Fecha": _local_time([r["fecha"] for r in rows]),
            "Periodos": [len(p) for p in periods],
            "Desde": [p[0] if p else None for p in periods],
            "Hasta": [p[-1] if p else None for p in periods],
            "Documentos": [int(r.get("documentos", 0)) for r in rows],
        })
