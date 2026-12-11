"""Servicio de aplicación para el calendario de atención.

Coordina la resolución de horarios vigentes por fecha y prioridad, y el CRUD
de entradas de calendario. Depende solo de puertos del dominio.
"""

import logging
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from app.domain.entities.calendar import CalendarEntry
from app.domain.ports.audit_port import AuditPort
from app.domain.ports.calendar_port import CalendarPort

LOGGER = logging.getLogger(__name__)

TZ_BOLOGNA = ZoneInfo("America/Bogota")


class CalendarService:
    """Caso de uso para gestión del calendario de atención."""

    def __init__(
        self,
        calendar_port: CalendarPort,
        audit_port: AuditPort | None = None,
    ) -> None:
        self._calendar = calendar_port
        self._audit = audit_port

    async def get_horario_vigente(
        self, tenant_id: str, fecha: str
    ) -> CalendarEntry | None:
        """Retorna la entrada de calendario vigente para una fecha.

        Args:
            tenant_id (str): Identificador del organismo.
            fecha (str): Fecha en formato YYYY-MM-DD (Bogotá).

        Returns:
            CalendarEntry | None: Entrada vigente o None.
        """
        return await self._calendar.get_horario_vigente(tenant_id, fecha)

    async def listar(
        self,
        tenant_id: str,
        tipo: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[CalendarEntry]:
        """Lista entradas de calendario con filtros opcionales."""
        return await self._calendar.list(
            tenant_id=tenant_id,
            tipo=tipo,  # type: ignore[arg-type]
            limit=limit,
            offset=offset,
        )

    async def crear(
        self,
        tipo: str,
        fecha_inicio: datetime,
        fecha_fin: datetime,
        hora_inicio: str | None,
        hora_fin: str | None,
        servicios_afectados: list[str],
        mensaje_publico: str | None,
        nota_interna: str | None,
        acto_soporte: str | None,
        prioridad: int,
        vigente_desde: datetime,
        vigente_hasta: datetime | None,
        usuario_id: int,
    ) -> CalendarEntry:
        """Crea una entrada de calendario y registra auditoría."""
        entry = CalendarEntry(
            fecha_inicio=fecha_inicio,
            fecha_fin=fecha_fin,
            tipo=tipo,  # type: ignore[arg-type]
            hora_inicio=hora_inicio,
            hora_fin=hora_fin,
            servicios_afectados=servicios_afectados,
            mensaje_publico=mensaje_publico,
            nota_interna=nota_interna,
            acto_soporte=acto_soporte,
            prioridad=prioridad,
            vigente_desde=vigente_desde,
            vigente_hasta=vigente_hasta,
        )
        creada = await self._calendar.create(entry, usuario_id)

        if self._audit:
            await self._audit.register(
                accion="crear",
                entidad="calendario_atencion",
                entidad_id=str(creada.id),
                usuario_id=usuario_id,
                datos_despues={
                    "tipo": creada.tipo,
                    "fecha_inicio": str(creada.fecha_inicio),
                    "fecha_fin": str(creada.fecha_fin),
                    "prioridad": creada.prioridad,
                    "mensaje_publico": creada.mensaje_publico,
                },
            )

        LOGGER.info(
            "Entrada de calendario creada: tipo=%s fecha_inicio=%s fecha_fin=%s prioridad=%s",
            creada.tipo,
            creada.fecha_inicio,
            creada.fecha_fin,
            creada.prioridad,
        )
        return creada

    async def actualizar(
        self,
        entry_id: int,
        datos: dict[str, Any],
        usuario_id: int,
    ) -> CalendarEntry | None:
        """Actualiza una entrada de calendario y registra auditoría."""
        actualizada = await self._calendar.update(entry_id, datos, usuario_id)

        if self._audit and actualizada:
            await self._audit.register(
                accion="editar",
                entidad="calendario_atencion",
                entidad_id=str(entry_id),
                usuario_id=usuario_id,
                datos_antes={"id": entry_id},
                datos_despues=datos,
            )

        return actualizada

    async def eliminar(self, entry_id: int, usuario_id: int) -> bool:
        """Elimina una entrada de calendario y registra auditoría."""
        resultado = await self._calendar.delete(entry_id, usuario_id)

        if self._audit and resultado:
            await self._audit.register(
                accion="eliminar",
                entidad="calendario_atencion",
                entidad_id=str(entry_id),
                usuario_id=usuario_id,
            )

        return resultado
