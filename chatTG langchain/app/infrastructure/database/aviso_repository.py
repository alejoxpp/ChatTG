"""Repositorio de avisos en PostgreSQL."""

import json
import logging
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import text

from app.core.config import get_settings
from app.domain.entities.sede_canal_aviso import AvisoEntry
from app.domain.ports.aviso_port import AvisoPort
from app.infrastructure.database.connection import create_database_engine

LOGGER = logging.getLogger(__name__)


class AvisoRepositoryAdapter(AvisoPort):
    """Persistencia de avisos en PostgreSQL."""

    def __init__(self) -> None:
        self._settings = get_settings()
        self._engine = create_database_engine(self._settings)

    async def listar(
        self,
        tenant_id: str,
        activo: bool | None = None,
        fecha: str | None = None,
    ) -> list[AvisoEntry]:
        condiciones = ["1=1"]
        params: dict[str, Any] = {}
        if activo is not None:
            condiciones.append("activo = :activo")
            params["activo"] = activo
        if fecha is not None:
            fecha_dt = datetime.strptime(fecha, "%Y-%m-%d").replace(tzinfo=UTC)
            condiciones.append("fecha_inicio <= :fecha")
            condiciones.append("(fecha_fin IS NULL OR fecha_fin >= :fecha)")
            params["fecha"] = fecha_dt
        where_clause = " AND ".join(condiciones)

        async with self._engine.connect() as conn:
            rows = await conn.execute(
                text(
                    f"SELECT id, titulo, contenido, tipo, fecha_inicio, fecha_fin, "
                    f"canales, activo, creado_en, actualizado_en FROM avisos "
                    f"WHERE {where_clause} ORDER BY fecha_inicio DESC"
                ),
                params,
            )
            result_rows = rows.fetchall()

        return [self._row_to_entry(row) for row in result_rows]

    async def crear(self, entrada: AvisoEntry, usuario_id: int) -> AvisoEntry:
        async with self._engine.begin() as conn:
            result = await conn.execute(
                text(
                    "INSERT INTO avisos (titulo, contenido, tipo, fecha_inicio, "
                    "fecha_fin, canales, activo, creado_en, actualizado_en) "
                    "VALUES (:titulo, :contenido, :tipo, :fecha_inicio, :fecha_fin, "
                    "CAST(:canales AS jsonb), :activo, :creado_en, :actualizado_en) "
                    "RETURNING id, titulo, contenido, tipo, fecha_inicio, fecha_fin, "
                    "canales, activo, creado_en, actualizado_en"
                ),
                {
                    "titulo": entrada.titulo,
                    "contenido": entrada.contenido,
                    "tipo": entrada.tipo,
                    "fecha_inicio": entrada.fecha_inicio or datetime.now(UTC),
                    "fecha_fin": entrada.fecha_fin,
                    "canales": json.dumps(entrada.canales or []),
                    "activo": entrada.activo,
                    "creado_en": datetime.now(UTC),
                    "actualizado_en": datetime.now(UTC),
                },
            )
            row = result.fetchone()

        if not row:
            raise RuntimeError("No se pudo crear el aviso")
        return self._row_to_entry(row)

    async def actualizar(
        self, aviso_id: int, datos: dict[str, Any], usuario_id: int
    ) -> AvisoEntry | None:
        set_parts = []
        params: dict[str, Any] = {"aviso_id": aviso_id}

        for key, value in datos.items():
            if key == "canales":
                set_parts.append("canales = CAST(:canales AS jsonb)")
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
                    f"UPDATE avisos SET {', '.join(set_parts)} WHERE id = :aviso_id "
                    "RETURNING id, titulo, contenido, tipo, fecha_inicio, fecha_fin, "
                    "canales, activo, creado_en, actualizado_en"
                ),
                params,
            )
            row = result.fetchone()

        if not row:
            return None
        return self._row_to_entry(row)

    async def eliminar(self, aviso_id: int, usuario_id: int, hard: bool = False) -> bool:
        async with self._engine.begin() as conn:
            if hard:
                result = await conn.execute(
                    text("DELETE FROM avisos WHERE id = :aviso_id"),
                    {"aviso_id": aviso_id},
                )
            else:
                result = await conn.execute(
                    text(
                        "UPDATE avisos SET activo = FALSE, actualizado_en = :actualizado_en "
                        "WHERE id = :aviso_id"
                    ),
                    {"aviso_id": aviso_id, "actualizado_en": datetime.now(UTC)},
                )
            return result.rowcount > 0

    def _row_to_entry(self, row: Any) -> AvisoEntry:
        return AvisoEntry(
            id=row[0],
            titulo=row[1],
            contenido=row[2],
            tipo=row[3],
            fecha_inicio=row[4],
            fecha_fin=row[5],
            canales=json.loads(row[6]) if isinstance(row[6], str) else (row[6] or []),
            activo=row[7],
        )
