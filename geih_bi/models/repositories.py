"""Repositorios: único punto de acceso a las colecciones de MongoDB."""
from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError

from geih_bi.models.user import Role, User

USERS = "usuarios"
ACCESS_LOG = "bitacora_accesos"
CUBE = "cubo_mensual"
FACT = "personas_mes"
QUALITY = "etl_calidad"
ETL_RUNS = "etl_ejecuciones"

LOGIN_EVENT = "inicio_sesion"
DENIED_EVENT = "acceso_denegado"

CUBE_MEASURES = [
    "n", "w_pob", "w_pet", "w_ft", "w_oci", "w_dsi", "w_fft",
    "w_ingreso", "w_ingreso_n", "w_horas", "w_horas_n",
    "w_informal", "w_informal_n", "w_semanas", "w_semanas_n",
]


class UserAlreadyExists(Exception):
    pass


class UserRepository:
    def __init__(self, db: Database) -> None:
        self._col = db[USERS]

    def find(self, username: str) -> User | None:
        doc = self._col.find_one({"_id": username})
        return User.from_document(doc) if doc else None

    def list(self) -> list[User]:
        return [User.from_document(d) for d in self._col.find().sort("_id", 1)]

    def create(self, user: User) -> None:
        try:
            self._col.insert_one(user.to_document())
        except DuplicateKeyError as exc:
            raise UserAlreadyExists(user.username) from exc

    def update(self, username: str, *, rol: Role | None = None, activo: bool | None = None) -> None:
        changes: dict = {}
        if rol is not None:
            changes["rol"] = rol.value
        if activo is not None:
            changes["activo"] = activo
        if changes:
            self._col.update_one({"_id": username}, {"$set": changes})

    def count_active_admins(self) -> int:
        return self._col.count_documents({"rol": Role.ADMINISTRADOR.value, "activo": True})


class AccessLogRepository:
    def __init__(self, db: Database) -> None:
        self._col = db[ACCESS_LOG]

    def record(self, username: str, success: bool) -> None:
        self._col.insert_one({"usuario": username, "evento": LOGIN_EVENT, "exitoso": success,
                              "fecha": datetime.now(timezone.utc)})

    def record_denied(self, username: str, page: str) -> None:
        """Intento de abrir una página que no corresponde al rol (HU 2)."""
        self._col.insert_one({"usuario": username, "evento": DENIED_EVENT, "exitoso": False, "pagina": page,
                              "fecha": datetime.now(timezone.utc)})

    def recent(self, limit: int = 100) -> list[dict]:
        return list(self._col.find({}, {"_id": 0}).sort([("fecha", -1), ("_id", -1)]).limit(limit))


class EtlRunRepository:
    def __init__(self, db: Database) -> None:
        self._col = db[ETL_RUNS]

    def recent(self, limit: int = 50) -> list[dict]:
        return list(self._col.find({}, {"_id": 0}).sort([("fecha", -1), ("_id", -1)]).limit(limit))


class _MeasureRepository:
    """Agrupa una colección y devuelve las sumas de ``CUBE_MEASURES`` por grupo."""

    def __init__(self, db: Database, collection: str) -> None:
        self._col = db[collection]

    def _measure_expressions(self) -> dict[str, dict]:
        raise NotImplementedError

    def aggregate(self, match: dict, group_by: list[str]) -> pd.DataFrame:
        group_id = {field: f"${field}" for field in group_by} if group_by else None
        pipeline = [
            {"$match": match},
            {"$group": {"_id": group_id, **self._measure_expressions()}},
        ]
        rows = list(self._col.aggregate(pipeline))
        if not rows:
            return pd.DataFrame(columns=group_by + CUBE_MEASURES)
        records = [{**(row["_id"] or {}), **{m: row[m] for m in CUBE_MEASURES}} for row in rows]
        return pd.DataFrame.from_records(records, columns=group_by + CUBE_MEASURES)


class CubeRepository(_MeasureRepository):
    """Consultas agregadas sobre ``cubo_mensual`` (sumas precalculadas)."""

    def __init__(self, db: Database) -> None:
        super().__init__(db, CUBE)

    def _measure_expressions(self) -> dict[str, dict]:
        return {m: {"$sum": f"${m}"} for m in CUBE_MEASURES}

    def available_periods(self) -> list[int]:
        return sorted(self._col.distinct("periodo"))


def _flag(field: str) -> dict:
    """Bandera 0/1; en el hecho un 0 o un nulo se guarda como campo ausente."""
    return {"$ifNull": [f"${field}", 0]}


def _present(field: str) -> dict:
    """El campo tiene un valor válido (el ETL anula los negativos, así que basta con >= 0)."""
    return {"$gte": [{"$ifNull": [f"${field}", -1]}, 0]}


def _weighted(condition: dict, value: str | None = None) -> tuple[dict, dict]:
    """Suma de ``fex * value`` y de ``fex`` sobre los registros que cumplen la condición."""
    amount = {"$multiply": ["$fex", f"${value}"]} if value else "$fex"
    return {"$sum": {"$cond": [condition, amount, 0]}}, {"$sum": {"$cond": [condition, "$fex", 0]}}


class FactRepository(_MeasureRepository):
    """Consultas sobre el hecho ``personas_mes``.

    Calcula las mismas medidas que el cubo (ver ``etl/aggregate.py``), de modo que los controladores
    pueden usar cualquiera de las dos fuentes. Se usa cuando hacen falta campos que el cubo no tiene
    (rama, posición ocupacional, tamaño de empresa) o la distribución del ingreso.
    """

    def __init__(self, db: Database) -> None:
        super().__init__(db, FACT)

    def _measure_expressions(self) -> dict[str, dict]:
        ocupado = {"$eq": [_flag("oci"), 1]}
        con_ingreso = {"$and": [ocupado, {"$gt": [{"$ifNull": ["$ingreso_laboral", 0]}, 0]}]}
        con_horas = {"$and": [ocupado, _present("horas_semanales")]}
        con_semanas = {"$and": [{"$eq": [_flag("dsi"), 1]}, _present("semanas_buscando")]}
        w_ingreso, w_ingreso_n = _weighted(con_ingreso, "ingreso_laboral")
        w_horas, w_horas_n = _weighted(con_horas, "horas_semanales")
        w_informal, w_informal_n = _weighted(_present("informal"), "informal")
        w_semanas, w_semanas_n = _weighted(con_semanas, "semanas_buscando")
        exprs = {
            "n": {"$sum": 1},
            "w_pob": {"$sum": "$fex"},
            **{f"w_{flag}": {"$sum": {"$multiply": ["$fex", _flag(flag)]}}
               for flag in ("pet", "ft", "oci", "dsi", "fft")},
            "w_ingreso": w_ingreso, "w_ingreso_n": w_ingreso_n,
            "w_horas": w_horas, "w_horas_n": w_horas_n,
            "w_informal": w_informal, "w_informal_n": w_informal_n,
            "w_semanas": w_semanas, "w_semanas_n": w_semanas_n,
        }
        assert list(exprs) == CUBE_MEASURES
        return exprs

    def incomes(self, match: dict, extra_fields: tuple[str, ...] = ()) -> pd.DataFrame:
        """Ingreso laboral y factor de expansión de los ocupados con ingreso > 0 (nunca se muestran
        registros individuales: el resultado solo alimenta estadísticas agregadas)."""
        query = {**match, "oci": 1, "ingreso_laboral": {"$gt": 0}}
        fields = ("ingreso_laboral", "fex", *extra_fields)
        docs = list(self._col.find(query, {"_id": 0, **{f: 1 for f in fields}}))
        return pd.DataFrame.from_records(docs, columns=list(fields))


class QualityRepository:
    def __init__(self, db: Database) -> None:
        self._col = db[QUALITY]

    def replace_all(self, rows: list[dict]) -> None:
        self._col.delete_many({})
        if rows:
            self._col.insert_many([{"_id": r["periodo"], **r} for r in rows])

    def list(self) -> list[dict]:
        return list(self._col.find({}, {"_id": 0}).sort("periodo", 1))
