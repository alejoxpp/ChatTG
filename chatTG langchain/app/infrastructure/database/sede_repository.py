"""Repositorio de sedes en PostgreSQL."""

import json
import logging
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import text

from app.core.config import get_settings
from app.domain.entities.sede_canal_aviso import SedeEntry
from app.domain.ports.sede_port import SedePort
from app.infrastructure.database.connection import create_database_engine

LOGGER = logging.getLogger(__name__)


class SedeRepositoryAdapter(SedePort):
    """Persistencia de sedes en PostgreSQL."""

    def __init__(self) -> None:
        self._settings = get_settings()
        self._engine = create_database_engine(self._settings)

    async def get_vigente(self, tenant_id: str) -> SedeEntry | None:
        async with self._engine.connect() as conn:
            result = await conn.execute(
                text(
                    "SELECT id, nombre, direccion, telefonos, correos, portal_web, "
                    "activo, vigencia_desde, vigencia_hasta, creado_en, actualizado_en "
                    "FROM sedes WHERE activo = TRUE "
                    "AND vigencia_desde <= :ahora "
                    "AND (vigencia_hasta IS NULL OR vigencia_hasta >= :ahora) "
                    "ORDER BY vigencia_desde DESC LIMIT 1"
                ),
                {"ahora": datetime.now(UTC)},
            )
            row = result.fetchone()

        if not row:
            return None
        return self._row_to_entry(row)

    async def listar(
        self, tenant_id: str, activo: bool | None = None
    ) -> list[SedeEntry]:
        condiciones = ["1=1"]
        params: dict[str, Any] = {}
        if activo is not None:
            condiciones.append("activo = :activo")
            params["activo"] = activo
        where_clause = " AND ".join(condiciones)

        async with self._engine.connect() as conn:
            rows = await conn.execute(
                text(
                    f"SELECT id, nombre, direccion, telefonos, correos, portal_web, "
                    f"activo, vigencia_desde, vigencia_hasta, creado_en, actualizado_en "
                    f"FROM sedes WHERE {where_clause} ORDER BY nombre"
                ),
                params,
            )
            result_rows = rows.fetchall()

        return [self._row_to_entry(row) for row in result_rows]

    async def crear(self, entrada: SedeEntry, usuario_id: int) -> SedeEntry:
        async with self._engine.begin() as conn:
            result = await conn.execute(
                text(
                    "INSERT INTO sedes (nombre, direccion, telefonos, correos, portal_web, "
                    "activo, vigencia_desde, vigencia_hasta, creado_en, actualizado_en) "
                    "VALUES (:nombre, :direccion, CAST(:telefonos AS jsonb), "
                    "CAST(:correos AS jsonb), "
                    ":portal_web, :activo, :vigencia_desde, :vigencia_hasta, "
                    ":creado_en, :actualizado_en) "
                    "RETURNING id, nombre, direccion, telefonos, correos, portal_web, "
                    "activo, vigencia_desde, vigencia_hasta, creado_en, actualizado_en"
                ),
                {
                    "nombre": entrada.nombre,
                    "direccion": entrada.direccion,
                    "telefonos": json.dumps(entrada.telefonos or []),
                    "correos": json.dumps(entrada.correos or []),
                    "portal_web": entrada.portal_web,
                    "activo": entrada.activo,
                    "vigencia_desde": entrada.vigencia_desde or datetime.now(UTC),
                    "vigencia_hasta": entrada.vigencia_hasta,
                    "creado_en": datetime.now(UTC),
                    "actualizado_en": datetime.now(UTC),
                },
            )
            row = result.fetchone()

        if not row:
            raise RuntimeError("No se pudo crear la sede")
        return self._row_to_entry(row)

    async def actualizar(
        self, sede_id: int, datos: dict[str, Any], usuario_id: int
    ) -> SedeEntry | None:
        set_parts = []
        params: dict[str, Any] = {"sede_id": sede_id}

        for key, value in datos.items():
            if key in ("telefonos", "correos"):
                set_parts.append(f"{key} = CAST(:{key} AS jsonb)")
                params[key] = json.dumps(value) if value is not None else "[]"
            else:
                set_parts.append(f"{key} = :{key}")
                params[key] = value

        if not set_parts:
            return None

        params["actualizado_en"] = datetime.now(UTC)
        set_parts.append("actualizado_en = :actualizado_en")

        async with self._engine.begin() as conn:
            result = await conn.execute(
                text(
                    f"UPDATE sedes SET {', '.join(set_parts)} WHERE id = :sede_id "
                    "RETURNING id, nombre, direccion, telefonos, correos, portal_web, "
                    "activo, vigencia_desde, vigencia_hasta, creado_en, actualizado_en"
                ),
                params,
            )
            row = result.fetchone()

        if not row:
            return None
        return self._row_to_entry(row)

    async def eliminar(self, sede_id: int, usuario_id: int, hard: bool = False) -> bool:
        async with self._engine.begin() as conn:
            if hard:
                result = await conn.execute(
                    text("DELETE FROM sedes WHERE id = :sede_id"),
                    {"sede_id": sede_id},
                )
            else:
                result = await conn.execute(
                    text(
                        "UPDATE sedes SET activo = FALSE, actualizado_en = :actualizado_en "
                        "WHERE id = :sede_id"
                    ),
                    {"sede_id": sede_id, "actualizado_en": datetime.now(UTC)},
                )
            return result.rowcount > 0

    def _row_to_entry(self, row: Any) -> SedeEntry:
        import json

        return SedeEntry(
            id=row[0],
            nombre=row[1],
            direccion=row[2],
            telefonos=json.loads(row[3]) if isinstance(row[3], str) else (row[3] or []),
            correos=json.loads(row[4]) if isinstance(row[4], str) else (row[4] or []),
            portal_web=row[5],
            activo=row[6],
            vigencia_desde=row[7],
            vigencia_hasta=row[8],
        )
