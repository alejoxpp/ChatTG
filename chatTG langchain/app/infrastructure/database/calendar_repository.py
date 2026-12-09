"""Repositorio de calendario de atención en PostgreSQL.

Implementa CalendarPort persistiendo entradas en la tabla calendario_atencion.
El acceso usa raw SQL con SQLAlchemy async, siguiendo el patrón del código
existente (pgvector_retriever, postgres_memory).
"""

import json
import logging
from datetime import datetime, timezone
from typing import List

from app.core.config import get_settings
from app.domain.entities.calendar import CalendarEntry, TipoCalendario
from app.domain.ports.calendar_port import CalendarPort
from app.infrastructure.database.connection import create_database_engine
from sqlalchemy import text

LOGGER = logging.getLogger(__name__)


class CalendarRepositoryAdapter(CalendarPort):
    """Persistencia de calendario de atención en PostgreSQL."""

    def __init__(self) -> None:
        self._settings = get_settings()
        self._engine = create_database_engine(self._settings)

    async def get_horario_vigente(
        self, tenant_id: str, fecha: str
    ) -> CalendarEntry | None:
        """Retorna la entrada de calendario vigente para una fecha dada.

        Resuelve por prioridad: cierre o falla urgente > excepción > festivo
        > regular. La fecha se compara contra fecha_inicio/fecha_fin y la
        vigencia de la entrada.
        """
        fecha_dt = datetime.strptime(fecha, "%Y-%m-%d").replace(
            tzinfo=timezone.utc
        )

        async with self._engine.connect() as conn:
            result = await conn.execute(
                text(
                    "SELECT id, tipo, fecha_inicio, fecha_fin, hora_inicio, "
                    "hora_fin, servicios_afectados, mensaje_publico, "
                    "nota_interna, acto_soporte, prioridad, vigente_desde, "
                    "vigente_hasta, creado_en, actualizado_en "
                    "FROM calendario_atencion "
                    "WHERE fecha_inicio <= :fecha "
                    "AND fecha_fin >= :fecha "
                    "AND vigente_desde <= :fecha "
                    "AND (vigente_hasta IS NULL OR vigente_hasta >= :fecha) "
                    "ORDER BY prioridad ASC, (fecha_fin - fecha_inicio) ASC "
                    "LIMIT 1"
                ),
                {"fecha": fecha_dt},
            )
            row = result.fetchone()

        if not row:
            return None

        return self._row_to_entry(row)

    async def list(
        self,
        tenant_id: str,
        tipo: TipoCalendario | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> List[CalendarEntry]:
        """Lista entradas de calendario con filtros opcionales."""
        condiciones = ["1=1"]
        params: dict = {"limit": limit, "offset": offset}

        if tipo:
            condiciones.append("tipo = :tipo")
            params["tipo"] = tipo

        where_clause = " AND ".join(condiciones)

        async with self._engine.connect() as conn:
            rows = await conn.execute(
                text(
                    f"SELECT id, tipo, fecha_inicio, fecha_fin, hora_inicio, "
                    f"hora_fin, servicios_afectados, mensaje_publico, "
                    f"nota_interna, acto_soporte, prioridad, vigente_desde, "
                    f"vigente_hasta, creado_en, actualizado_en "
                    f"FROM calendario_atencion WHERE {where_clause} "
                    f"ORDER BY fecha_inicio DESC LIMIT :limit OFFSET :offset"
                ),
                params,
            )
            result_rows = rows.fetchall()

        return [self._row_to_entry(row) for row in result_rows]

    async def create(self, entry: CalendarEntry, usuario_id: int) -> CalendarEntry:
        """Crea una entrada de calendario."""
        async with self._engine.begin() as conn:
            result = await conn.execute(
                text(
                    "INSERT INTO calendario_atencion "
                    "(tipo, fecha_inicio, fecha_fin, hora_inicio, hora_fin, "
                    "servicios_afectados, mensaje_publico, nota_interna, "
                    "acto_soporte, prioridad, vigente_desde, vigente_hasta, "
                    "creado_en, actualizado_en) "
                    "VALUES (:tipo, :fecha_inicio, :fecha_fin, :hora_inicio, "
                    ":hora_fin, CAST(:servicios_afectados AS jsonb), :mensaje_publico, "
                    ":nota_interna, :acto_soporte, :prioridad, "
                    ":vigente_desde, :vigente_hasta, :creado_en, "
                    ":actualizado_en) "
                    "RETURNING id, tipo, fecha_inicio, fecha_fin, hora_inicio, "
                    "hora_fin, servicios_afectados, mensaje_publico, "
                    "nota_interna, acto_soporte, prioridad, vigente_desde, "
                    "vigente_hasta, creado_en, actualizado_en"
                ),
                {
                    "tipo": entry.tipo,
                    "fecha_inicio": entry.fecha_inicio,
                    "fecha_fin": entry.fecha_fin,
                    "hora_inicio": entry.hora_inicio,
                    "hora_fin": entry.hora_fin,
                    "servicios_afectados": (
                        json.dumps(entry.servicios_afectados)
                        if entry.servicios_afectados
                        else "[]"
                    ),
                    "mensaje_publico": entry.mensaje_publico,
                    "nota_interna": entry.nota_interna,
                    "acto_soporte": entry.acto_soporte,
                    "prioridad": entry.prioridad,
                    "vigente_desde": entry.vigente_desde
                    or datetime.now(timezone.utc),
                    "vigente_hasta": entry.vigente_hasta,
                    "creado_en": datetime.now(timezone.utc),
                    "actualizado_en": datetime.now(timezone.utc),
                },
            )
            row = result.fetchone()

        if not row:
            raise RuntimeError("No se pudo crear la entrada de calendario")

        return self._row_to_entry(row)

    async def update(
        self,
        entry_id: int,
        datos: dict,
        usuario_id: int,
    ) -> CalendarEntry | None:
        """Actualiza una entrada de calendario."""
        set_parts = []
        params: dict = {"entry_id": entry_id}

        for key, value in datos.items():
            if key in ("servicios_afectados",):
                set_parts.append(f"{key} = CAST(:{key} AS jsonb)")
                params[key] = json.dumps(value) if value is not None else "[]"
            else:
                set_parts.append(f"{key} = :{key}")
                params[key] = value

        params["actualizado_en"] = datetime.now(timezone.utc)
        set_parts.append("actualizado_en = :actualizado_en")

        async with self._engine.begin() as conn:
            result = await conn.execute(
                text(
                    f"UPDATE calendario_atencion SET {', '.join(set_parts)} "
                    f"WHERE id = :entry_id "
                    f"RETURNING id, tipo, fecha_inicio, fecha_fin, hora_inicio, "
                    f"hora_fin, servicios_afectados, mensaje_publico, "
                    f"nota_interna, acto_soporte, prioridad, vigente_desde, "
                    f"vigente_hasta, creado_en, actualizado_en"
                ),
                params,
            )
            row = result.fetchone()

        if not row:
            return None

        return self._row_to_entry(row)

    async def delete(self, entry_id: int, usuario_id: int) -> bool:
        """Elimina una entrada de calendario."""
        async with self._engine.begin() as conn:
            result = await conn.execute(
                text(
                    "DELETE FROM calendario_atencion WHERE id = :entry_id"
                ),
                {"entry_id": entry_id},
            )
            return result.rowcount > 0

    def _row_to_entry(self, row) -> CalendarEntry:
        """Convierte una fila de BD en CalendarEntry."""
        return CalendarEntry(
            id=row[0],
            tipo=row[1],
            fecha_inicio=row[2],
            fecha_fin=row[3],
            hora_inicio=row[4],
            hora_fin=row[5],
            servicios_afectados=row[6] or [],
            mensaje_publico=row[7],
            nota_interna=row[8],
            acto_soporte=row[9],
            prioridad=row[10],
            vigente_desde=row[11],
            vigente_hasta=row[12],
            creado_en=row[13],
            actualizado_en=row[14],
        )
