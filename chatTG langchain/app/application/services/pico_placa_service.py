"""Servicio de aplicación para reglas de pico y placa.

Coordina la resolución de la regla vigente por fecha y tipo de vehículo, y el
CRUD de reglas. Depende solo de puertos del dominio.
"""

import logging
from datetime import datetime
from typing import Any

from app.application.services.knowledge_render import pico_placa_a_documento
from app.domain.entities.knowledge import KnowledgeDocument
from app.domain.entities.pico_placa import PicoPlacaEntry, TipoVehiculoPico
from app.domain.ports.audit_port import AuditPort
from app.domain.ports.knowledge_sync_port import KnowledgeSyncPort
from app.domain.ports.pico_placa_port import PicoPlacaPort

LOGGER = logging.getLogger(__name__)


class PicoPlacaService:
    """Caso de uso para gestión de pico y placa."""

    def __init__(
        self,
        pico_placa_port: PicoPlacaPort,
        audit_port: AuditPort | None = None,
        knowledge_port: KnowledgeSyncPort | None = None,
    ) -> None:
        self._pico_placa = pico_placa_port
        self._audit = audit_port
        self._knowledge = knowledge_port

    async def _publicar(self, documento: KnowledgeDocument, usuario_id: int) -> None:
        if self._knowledge is None:
            return
        try:
            await self._knowledge.upsert(documento, usuario_id)
        except Exception:  # noqa: BLE001
            LOGGER.exception("No se pudo publicar %s en el chat", documento.entidad)

    async def _desactivar(self, entidad_id: int) -> None:
        if self._knowledge is None:
            return
        try:
            await self._knowledge.deactivate("pico_placa", entidad_id)
        except Exception:  # noqa: BLE001
            LOGGER.exception("No se pudo desactivar la regla %s", entidad_id)

    async def _purgar(self, entidad_id: int) -> None:
        if self._knowledge is None:
            return
        try:
            await self._knowledge.purge("pico_placa", entidad_id)
        except Exception:  # noqa: BLE001
            LOGGER.exception("No se pudo purgar la regla %s", entidad_id)

    async def listar(
        self,
        fecha: str | None = None,
        tipo_vehiculo: TipoVehiculoPico | None = None,
        activo: bool | None = None,
    ) -> list[PicoPlacaEntry]:
        """Lista reglas de pico y placa con filtros opcionales."""
        return await self._pico_placa.listar(
            fecha=fecha, tipo_vehiculo=tipo_vehiculo, activo=activo
        )

    async def get_vigente(
        self, fecha: str, tipo_vehiculo: TipoVehiculoPico
    ) -> PicoPlacaEntry | None:
        """Retorna la regla vigente para una fecha y tipo de vehículo."""
        return await self._pico_placa.get_vigente(fecha, tipo_vehiculo)

    async def crear(
        self,
        fecha: datetime,
        digitos: str | None,
        tipo_vehiculo: TipoVehiculoPico,
        horario_inicio: str | None,
        horario_fin: str | None,
        regla_oficial: str | None,
        vigencia_desde: datetime | None,
        usuario_id: int,
    ) -> PicoPlacaEntry:
        """Crea una regla de pico y placa y registra auditoría."""
        entrada = PicoPlacaEntry(
            fecha=fecha,
            digitos=digitos,
            tipo_vehiculo=tipo_vehiculo,
            horario_inicio=horario_inicio,
            horario_fin=horario_fin,
            regla_oficial=regla_oficial,
            vigencia_desde=vigencia_desde,
        )
        creada = await self._pico_placa.crear(entrada, usuario_id)

        if self._audit:
            await self._audit.register(
                accion="crear",
                entidad="pico_placa",
                entidad_id=str(creada.id),
                usuario_id=usuario_id,
                datos_despues={
                    "fecha": str(creada.fecha),
                    "digitos": creada.digitos,
                    "tipo_vehiculo": creada.tipo_vehiculo,
                },
            )

        LOGGER.info(
            "Regla de pico y placa creada: fecha=%s digitos=%s tipo=%s",
            creada.fecha,
            creada.digitos,
            creada.tipo_vehiculo,
        )
        await self._publicar(pico_placa_a_documento(creada), usuario_id)
        return creada

    async def actualizar(
        self, regla_id: int, datos: dict[str, Any], usuario_id: int
    ) -> PicoPlacaEntry | None:
        """Actualiza una regla de pico y placa y registra auditoría."""
        actualizada = await self._pico_placa.actualizar(regla_id, datos, usuario_id)

        if self._audit and actualizada:
            await self._audit.register(
                accion="editar",
                entidad="pico_placa",
                entidad_id=str(regla_id),
                usuario_id=usuario_id,
                datos_antes={"id": regla_id},
                datos_despues=datos,
            )

        if actualizada:
            await self._publicar(pico_placa_a_documento(actualizada), usuario_id)
        return actualizada

    async def eliminar(
        self, regla_id: int, usuario_id: int, hard: bool = False
    ) -> bool:
        """Elimina una regla (definitivo si ``hard``) y registra auditoría."""
        resultado = await self._pico_placa.eliminar(
            regla_id, usuario_id, hard=hard
        )

        if self._audit and resultado:
            await self._audit.register(
                accion="eliminar_definitivo" if hard else "eliminar",
                entidad="pico_placa",
                entidad_id=str(regla_id),
                usuario_id=usuario_id,
            )

        if resultado:
            if hard:
                await self._purgar(regla_id)
            else:
                await self._desactivar(regla_id)
        return resultado
