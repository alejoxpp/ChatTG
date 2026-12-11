"""Repositorio de auditoría basado en PostgreSQL.

Implementa AuditPort persistiendo entradas de auditoría en la tabla
audit_log para trazabilidad de acciones del panel de edición.
"""

import json
import logging
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import text

from app.core.config import get_settings
from app.domain.entities.admin import AuditEntry
from app.domain.ports.audit_port import AuditPort
from app.infrastructure.database.connection import create_database_engine

LOGGER = logging.getLogger(__name__)


class AuditRepositoryAdapter(AuditPort):
    """Persistencia de auditoría en PostgreSQL."""

    def __init__(self) -> None:
        self._settings = get_settings()
        self._engine = create_database_engine(self._settings)

    async def register(
        self,
        accion: str,
        entidad: str,
        entidad_id: str,
        usuario_id: int | None = None,
        datos_antes: dict[str, Any] | None = None,
        datos_despues: dict[str, Any] | None = None,
        ip: str | None = None,
    ) -> AuditEntry:
        """Registra una acción de auditoría en la base de datos."""
        async with self._engine.begin() as conn:
            result = await conn.execute(
                text(
                    "INSERT INTO audit_log "
                    "(usuario_id, accion, entidad, entidad_id, "
                    "datos_antes, datos_despues, ip, fecha) "
                    "VALUES (:usuario_id, :accion, :entidad, :entidad_id, "
                    "CAST(:datos_antes AS jsonb), CAST(:datos_despues AS jsonb), :ip, :fecha) "
                    "RETURNING id, usuario_id, accion, entidad, entidad_id, "
                    "datos_antes, datos_despues, ip, fecha"
                ),
                {
                    "usuario_id": usuario_id,
                    "accion": accion,
                    "entidad": entidad,
                    "entidad_id": entidad_id,
                    "datos_antes": (
                        json.dumps(datos_antes, default=str)
                        if datos_antes is not None
                        else None
                    ),
                    "datos_despues": (
                        json.dumps(datos_despues, default=str)
                        if datos_despues is not None
                        else None
                    ),
                    "ip": ip,
                    "fecha": datetime.now(UTC),
                },
            )
            row = result.fetchone()

        if not row:
            raise RuntimeError("No se pudo registrar la entrada de auditoría")

        return AuditEntry(
            id=row[0],
            usuario_id=row[1],
            accion=row[2],
            entidad=row[3],
            entidad_id=row[4],
            datos_antes=row[5],
            datos_despues=row[6],
            ip=row[7],
            fecha=row[8],
        )

    async def list(
        self,
        entidad: str | None = None,
        accion: str | None = None,
        usuario_id: int | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[AuditEntry]:
        """Lista entradas de auditoría con filtros opcionales."""
        condiciones = ["1=1"]
        params: dict[str, Any] = {"limit": limit, "offset": offset}

        if entidad:
            condiciones.append("entidad = :entidad")
            params["entidad"] = entidad
        if accion:
            condiciones.append("accion = :accion")
            params["accion"] = accion
        if usuario_id is not None:
            condiciones.append("usuario_id = :usuario_id")
            params["usuario_id"] = usuario_id

        where_clause = " AND ".join(condiciones)

        async with self._engine.connect() as conn:
            rows = await conn.execute(
                text(
                    f"SELECT id, usuario_id, accion, entidad, entidad_id, "
                    f"datos_antes, datos_despues, ip, fecha "
                    f"FROM audit_log WHERE {where_clause} "
                    f"ORDER BY fecha DESC LIMIT :limit OFFSET :offset"
                ),
                params,
            )
            result_rows = rows.fetchall()

        return [
            AuditEntry(
                id=row[0],
                usuario_id=row[1],
                accion=row[2],
                entidad=row[3],
                entidad_id=row[4],
                datos_antes=row[5],
                datos_despues=row[6],
                ip=row[7],
                fecha=row[8],
            )
            for row in result_rows
        ]
