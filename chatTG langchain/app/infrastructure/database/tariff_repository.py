"""Repositorio de tarifas versionadas en PostgreSQL.

Implementa TariffPort persistiendo tarifas en la tabla tarifas.
El acceso usa raw SQL con SQLAlchemy async.
"""

import logging
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import text

from app.core.config import get_settings
from app.domain.entities.tariff import TarifaEntry, TipoVehiculo
from app.domain.ports.tariff_port import TariffPort
from app.infrastructure.database.connection import create_database_engine

LOGGER = logging.getLogger(__name__)


class TariffRepositoryAdapter(TariffPort):
    """Persistencia de tarifas versionadas en PostgreSQL."""

    def __init__(self) -> None:
        self._settings = get_settings()
        self._engine = create_database_engine(self._settings)

    async def get_tarifa_vigente(
        self,
        tenant_id: str,
        tramite: str,
        tipo_vehiculo: TipoVehiculo,
        vigencia: int | None = None,
        fecha: str | None = None,
    ) -> TarifaEntry | None:
        """Retorna la tarifa vigente para un trámite y tipo de vehículo."""
        condiciones = [
            "es_borrado = FALSE",
            "tramite = :tramite",
            "tipo_vehiculo = :tipo_vehiculo",
        ]
        params: dict[str, Any] = {
            "tramite": tramite,
            "tipo_vehiculo": tipo_vehiculo,
        }

        if vigencia is not None:
            condiciones.append("vigencia = :vigencia")
            params["vigencia"] = vigencia

        if fecha is not None:
            fecha_dt = datetime.strptime(fecha, "%Y-%m-%d").replace(
                tzinfo=UTC
            )
            condiciones.append("vigente_desde <= :fecha")
            condiciones.append("(vigente_hasta IS NULL OR vigente_hasta >= :fecha)")
            params["fecha"] = fecha_dt

        where_clause = " AND ".join(condiciones)

        orden = "vigencia DESC, version DESC"
        if vigencia is not None:
            orden = "version DESC"

        async with self._engine.connect() as conn:
            result = await conn.execute(
                text(
                    f"SELECT id, vigencia, tipo_vehiculo, tramite, concepto, valor, "
                    f"moneda, fuente, fecha_publicacion, vigente_desde, vigente_hasta, "
                    f"version, es_borrado, creado_en, actualizado_en "
                    f"FROM tarifas WHERE {where_clause} "
                    f"ORDER BY {orden} LIMIT 1"
                ),
                params,
            )
            row = result.fetchone()

        if not row:
            return None

        return self._row_to_entry(row)

    async def listar(
        self,
        tenant_id: str,
        vigencia: int | None = None,
        tipo_vehiculo: TipoVehiculo | None = None,
        tramite: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[TarifaEntry]:
        """Lista tarifas con filtros opcionales."""
        condiciones = ["es_borrado = FALSE"]
        params: dict[str, Any] = {"limit": limit, "offset": offset}

        if vigencia is not None:
            condiciones.append("vigencia = :vigencia")
            params["vigencia"] = vigencia
        if tipo_vehiculo is not None:
            condiciones.append("tipo_vehiculo = :tipo_vehiculo")
            params["tipo_vehiculo"] = tipo_vehiculo
        if tramite is not None:
            condiciones.append("tramite = :tramite")
            params["tramite"] = tramite

        where_clause = " AND ".join(condiciones)

        async with self._engine.connect() as conn:
            rows = await conn.execute(
                text(
                    f"SELECT id, vigencia, tipo_vehiculo, tramite, concepto, valor, "
                    f"moneda, fuente, fecha_publicacion, vigente_desde, vigente_hasta, "
                    f"version, es_borrado, creado_en, actualizado_en "
                    f"FROM tarifas WHERE {where_clause} "
                    f"ORDER BY vigencia DESC, tipo_vehiculo, tramite, concepto "
                    f"LIMIT :limit OFFSET :offset"
                ),
                params,
            )
            result_rows = rows.fetchall()

        return [self._row_to_entry(row) for row in result_rows]

    async def crear(self, entrada: TarifaEntry, usuario_id: int) -> TarifaEntry:
        """Crea una entrada de tarifa."""
        async with self._engine.begin() as conn:
            result = await conn.execute(
                text(
                    "INSERT INTO tarifas "
                    "(vigencia, tipo_vehiculo, tramite, concepto, valor, moneda, "
                    "fuente, fecha_publicacion, vigente_desde, vigente_hasta, "
                    "version, es_borrado, creado_en, actualizado_en) "
                    "VALUES (:vigencia, :tipo_vehiculo, :tramite, :concepto, "
                    ":valor, :moneda, :fuente, :fecha_publicacion, "
                    ":vigente_desde, :vigente_hasta, :version, :es_borrado, "
                    ":creado_en, :actualizado_en) "
                    "RETURNING id, vigencia, tipo_vehiculo, tramite, concepto, "
                    "valor, moneda, fuente, fecha_publicacion, vigente_desde, "
                    "vigente_hasta, version, es_borrado, creado_en, actualizado_en"
                ),
                {
                    "vigencia": entrada.vigencia,
                    "tipo_vehiculo": entrada.tipo_vehiculo,
                    "tramite": entrada.tramite,
                    "concepto": entrada.concepto,
                    "valor": entrada.valor,
                    "moneda": entrada.moneda,
                    "fuente": entrada.fuente,
                    "fecha_publicacion": entrada.fecha_publicacion
                    or datetime.now(UTC),
                    "vigente_desde": entrada.vigente_desde
                    or datetime.now(UTC),
                    "vigente_hasta": entrada.vigente_hasta,
                    "version": entrada.version,
                    "es_borrado": entrada.es_borrado,
                    "creado_en": datetime.now(UTC),
                    "actualizado_en": datetime.now(UTC),
                },
            )
            row = result.fetchone()

        if not row:
            raise RuntimeError("No se pudo crear la tarifa")

        return self._row_to_entry(row)

    async def eliminar(self, tarifa_id: int, usuario_id: int, hard: bool = False) -> bool:
        """Marca una tarifa como borrada o la elimina físicamente si ``hard``."""
        async with self._engine.begin() as conn:
            if hard:
                result = await conn.execute(
                    text("DELETE FROM tarifas WHERE id = :tarifa_id"),
                    {"tarifa_id": tarifa_id},
                )
            else:
                result = await conn.execute(
                    text(
                        "UPDATE tarifas SET es_borrado = TRUE, "
                        "actualizado_en = :actualizado_en WHERE id = :tarifa_id"
                    ),
                    {
                        "tarifa_id": tarifa_id,
                        "actualizado_en": datetime.now(UTC),
                    },
                )
            return result.rowcount > 0

    def _row_to_entry(self, row: Any) -> TarifaEntry:
        """Convierte una fila de BD en TarifaEntry."""
        return TarifaEntry(
            id=row[0],
            vigencia=row[1],
            tipo_vehiculo=row[2],
            tramite=row[3],
            concepto=row[4],
            valor=row[5],
            moneda=row[6],
            fuente=row[7],
            fecha_publicacion=row[8],
            vigente_desde=row[9],
            vigente_hasta=row[10],
            version=row[11],
            es_borrado=row[12],
            creado_en=row[13],
            actualizado_en=row[14],
        )
