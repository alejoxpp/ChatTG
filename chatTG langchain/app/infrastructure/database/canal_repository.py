"""Repositorio de canales en PostgreSQL."""

import logging
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import text

from app.core.config import get_settings
from app.domain.entities.sede_canal_aviso import CanalEntry, TipoCanal
from app.domain.ports.canal_port import CanalPort
from app.infrastructure.database.connection import create_database_engine

LOGGER = logging.getLogger(__name__)


class CanalRepositoryAdapter(CanalPort):
    """Persistencia de canales en PostgreSQL."""

    def __init__(self) -> None:
        self._settings = get_settings()
        self._engine = create_database_engine(self._settings)

    async def listar(
        self,
        tenant_id: str,
        activo: bool | None = None,
        tipo: TipoCanal | None = None,
    ) -> list[CanalEntry]:
        condiciones = ["1=1"]
        params: dict[str, Any] = {}
        if activo is not None:
            condiciones.append("activo = :activo")
            params["activo"] = activo
        if tipo is not None:
            condiciones.append("tipo = :tipo")
            params["tipo"] = tipo
        where_clause = " AND ".join(condiciones)

        async with self._engine.connect() as conn:
            rows = await conn.execute(
                text(
                    f"SELECT id, tipo, valor, activo, vigencia_desde, vigencia_hasta, "
                    f"creado_en, actualizado_en FROM canales WHERE {where_clause} "
                    f"ORDER BY tipo, valor"
                ),
                params,
            )
            result_rows = rows.fetchall()

        return [self._row_to_entry(row) for row in result_rows]

    async def crear(self, entrada: CanalEntry, usuario_id: int) -> CanalEntry:
        async with self._engine.begin() as conn:
            result = await conn.execute(
                text(
                    "INSERT INTO canales (tipo, valor, activo, vigencia_desde, "
                    "vigencia_hasta, creado_en, actualizado_en) "
                    "VALUES (:tipo, :valor, :activo, :vigencia_desde, "
                    ":vigencia_hasta, :creado_en, :actualizado_en) "
                    "RETURNING id, tipo, valor, activo, vigencia_desde, "
                    "vigencia_hasta, creado_en, actualizado_en"
                ),
                {
                    "tipo": entrada.tipo,
                    "valor": entrada.valor,
                    "activo": entrada.activo,
                    "vigencia_desde": entrada.vigencia_desde or datetime.now(UTC),
                    "vigencia_hasta": entrada.vigencia_hasta,
                    "creado_en": datetime.now(UTC),
                    "actualizado_en": datetime.now(UTC),
                },
            )
            row = result.fetchone()

        if not row:
            raise RuntimeError("No se pudo crear el canal")
        return self._row_to_entry(row)

    async def actualizar(
        self, canal_id: int, datos: dict[str, Any], usuario_id: int
    ) -> CanalEntry | None:
        set_parts = []
        params: dict[str, Any] = {"canal_id": canal_id}

        for key, value in datos.items():
            set_parts.append(f"{key} = :{key}")
            params[key] = value

        if not set_parts:
            return None

        params["actualizado_en"] = datetime.now(UTC)
        set_parts.append("actualizado_en = :actualizado_en")

        async with self._engine.begin() as conn:
            result = await conn.execute(
                text(
                    f"UPDATE canales SET {', '.join(set_parts)} WHERE id = :canal_id "
                    "RETURNING id, tipo, valor, activo, vigencia_desde, vigencia_hasta, "
                    "creado_en, actualizado_en"
                ),
                params,
            )
            row = result.fetchone()

        if not row:
            return None
        return self._row_to_entry(row)

    async def eliminar(self, canal_id: int, usuario_id: int, hard: bool = False) -> bool:
        async with self._engine.begin() as conn:
            if hard:
                result = await conn.execute(
                    text("DELETE FROM canales WHERE id = :canal_id"),
                    {"canal_id": canal_id},
                )
            else:
                result = await conn.execute(
                    text(
                        "UPDATE canales SET activo = FALSE, actualizado_en = :actualizado_en "
                        "WHERE id = :canal_id"
                    ),
                    {"canal_id": canal_id, "actualizado_en": datetime.now(UTC)},
                )
            return result.rowcount > 0

    def _row_to_entry(self, row: Any) -> CanalEntry:
        return CanalEntry(
            id=row[0],
            tipo=row[1],
            valor=row[2],
            activo=row[3],
            vigencia_desde=row[4],
            vigencia_hasta=row[5],
        )
