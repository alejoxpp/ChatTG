"""Repositorio de reglas de pico y placa en PostgreSQL.

Implementa PicoPlacaPort persistiendo en la tabla pico_placa. Usa raw SQL con
SQLAlchemy async, siguiendo el patrón del resto de repositorios del proyecto.
"""

import logging
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import text

from app.core.config import get_settings
from app.domain.entities.pico_placa import PicoPlacaEntry, TipoVehiculoPico
from app.domain.ports.pico_placa_port import PicoPlacaPort
from app.infrastructure.database.connection import create_database_engine

LOGGER = logging.getLogger(__name__)

_COLUMNAS = (
    "id, fecha, digitos, tipo_vehiculo, horario_inicio, horario_fin, "
    "activo, regla_oficial, vigencia_desde, creado_en, actualizado_en"
)


def _parse_fecha(value: str) -> date:
    """Convierte una fecha ISO (con o sin hora) a datetime.date."""
    return date.fromisoformat(value[:10])


class PicoPlacaRepositoryAdapter(PicoPlacaPort):
    """Persistencia de reglas de pico y placa en PostgreSQL."""

    def __init__(self) -> None:
        self._settings = get_settings()
        self._engine = create_database_engine(self._settings)

    async def listar(
        self,
        fecha: str | None = None,
        tipo_vehiculo: TipoVehiculoPico | None = None,
        activo: bool | None = None,
    ) -> list[PicoPlacaEntry]:
        condiciones = ["1=1"]
        params: dict[str, Any] = {}
        if fecha is not None:
            condiciones.append("fecha::date = :fecha")
            params["fecha"] = _parse_fecha(fecha)
        if tipo_vehiculo is not None:
            condiciones.append("tipo_vehiculo = :tipo_vehiculo")
            params["tipo_vehiculo"] = tipo_vehiculo
        if activo is not None:
            condiciones.append("activo = :activo")
            params["activo"] = activo
        where_clause = " AND ".join(condiciones)

        async with self._engine.connect() as conn:
            rows = await conn.execute(
                text(
                    f"SELECT {_COLUMNAS} FROM pico_placa WHERE {where_clause} "
                    f"ORDER BY fecha DESC, tipo_vehiculo"
                ),
                params,
            )
            result_rows = rows.fetchall()

        return [self._row_to_entry(row) for row in result_rows]

    async def get_vigente(
        self, fecha: str, tipo_vehiculo: TipoVehiculoPico
    ) -> PicoPlacaEntry | None:
        async with self._engine.connect() as conn:
            result = await conn.execute(
                text(
                    f"SELECT {_COLUMNAS} FROM pico_placa "
                    "WHERE fecha::date = :fecha "
                    "AND activo = TRUE "
                    "AND (tipo_vehiculo = :tipo_vehiculo OR tipo_vehiculo = 'todos') "
                    "ORDER BY (tipo_vehiculo = :tipo_vehiculo) DESC, "
                    "vigencia_desde DESC LIMIT 1"
                ),
                {"fecha": _parse_fecha(fecha), "tipo_vehiculo": tipo_vehiculo},
            )
            row = result.fetchone()

        if not row:
            return None
        return self._row_to_entry(row)

    async def crear(
        self, entrada: PicoPlacaEntry, usuario_id: int
    ) -> PicoPlacaEntry:
        async with self._engine.begin() as conn:
            result = await conn.execute(
                text(
                    "INSERT INTO pico_placa (fecha, digitos, tipo_vehiculo, "
                    "horario_inicio, horario_fin, activo, regla_oficial, "
                    "vigencia_desde, creado_en, actualizado_en) "
                    "VALUES (:fecha, :digitos, :tipo_vehiculo, :horario_inicio, "
                    ":horario_fin, :activo, :regla_oficial, :vigencia_desde, "
                    ":creado_en, :actualizado_en) "
                    f"RETURNING {_COLUMNAS}"
                ),
                {
                    "fecha": entrada.fecha,
                    "digitos": entrada.digitos,
                    "tipo_vehiculo": entrada.tipo_vehiculo,
                    "horario_inicio": entrada.horario_inicio,
                    "horario_fin": entrada.horario_fin,
                    "activo": entrada.activo,
                    "regla_oficial": entrada.regla_oficial,
                    "vigencia_desde": entrada.vigencia_desde
                    or datetime.now(UTC),
                    "creado_en": datetime.now(UTC),
                    "actualizado_en": datetime.now(UTC),
                },
            )
            row = result.fetchone()

        if not row:
            raise RuntimeError("No se pudo crear la regla de pico y placa")
        return self._row_to_entry(row)

    async def actualizar(
        self, regla_id: int, datos: dict[str, Any], usuario_id: int
    ) -> PicoPlacaEntry | None:
        set_parts = []
        params: dict[str, Any] = {"regla_id": regla_id}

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
                    f"UPDATE pico_placa SET {', '.join(set_parts)} "
                    f"WHERE id = :regla_id RETURNING {_COLUMNAS}"
                ),
                params,
            )
            row = result.fetchone()

        if not row:
            return None
        return self._row_to_entry(row)

    async def eliminar(self, regla_id: int, usuario_id: int, hard: bool = False) -> bool:
        async with self._engine.begin() as conn:
            if hard:
                result = await conn.execute(
                    text("DELETE FROM pico_placa WHERE id = :regla_id"),
                    {"regla_id": regla_id},
                )
            else:
                result = await conn.execute(
                    text(
                        "UPDATE pico_placa SET activo = FALSE, "
                        "actualizado_en = :actualizado_en WHERE id = :regla_id"
                    ),
                    {
                        "regla_id": regla_id,
                        "actualizado_en": datetime.now(UTC),
                    },
                )
            return result.rowcount > 0

    def _row_to_entry(self, row: Any) -> PicoPlacaEntry:
        return PicoPlacaEntry(
            id=row[0],
            fecha=row[1],
            digitos=row[2],
            tipo_vehiculo=row[3],
            horario_inicio=row[4],
            horario_fin=row[5],
            activo=row[6],
            regla_oficial=row[7],
            vigencia_desde=row[8],
            creado_en=row[9],
            actualizado_en=row[10],
        )
