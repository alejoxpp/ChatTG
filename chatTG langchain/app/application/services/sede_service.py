"""Servicio de aplicación para gestión de sedes."""

import logging
from datetime import datetime
from typing import Any

from app.application.services.knowledge_render import sede_a_documento
from app.domain.entities.knowledge import KnowledgeDocument
from app.domain.entities.sede_canal_aviso import SedeEntry
from app.domain.ports.audit_port import AuditPort
from app.domain.ports.knowledge_sync_port import KnowledgeSyncPort
from app.domain.ports.sede_port import SedePort

LOGGER = logging.getLogger(__name__)


class SedeService:
    """Caso de uso para gestión de sedes."""

    def __init__(
        self,
        sede_port: SedePort,
        audit_port: AuditPort | None = None,
        knowledge_port: KnowledgeSyncPort | None = None,
    ) -> None:
        self._sede = sede_port
        self._audit = audit_port
        self._knowledge = knowledge_port

    async def _publicar(self, documento: KnowledgeDocument, usuario_id: int) -> None:
        if self._knowledge is None:
            return
        try:
            await self._knowledge.upsert(documento, usuario_id)
        except Exception:  # noqa: BLE001 - no romper el CRUD por la sincronización
            LOGGER.exception("No se pudo publicar %s en el chat", documento.entidad)

    async def _desactivar(self, entidad_id: int) -> None:
        if self._knowledge is None:
            return
        try:
            await self._knowledge.deactivate("sedes", entidad_id)
        except Exception:  # noqa: BLE001
            LOGGER.exception("No se pudo desactivar la sede %s en el chat", entidad_id)

    async def _purgar(self, entidad_id: int) -> None:
        if self._knowledge is None:
            return
        try:
            await self._knowledge.purge("sedes", entidad_id)
        except Exception:  # noqa: BLE001
            LOGGER.exception("No se pudo purgar la sede %s en el chat", entidad_id)

    async def get_vigente(self, tenant_id: str) -> SedeEntry | None:
        """Retorna la sede vigente para el tenant."""
        return await self._sede.get_vigente(tenant_id)

    async def listar(self, tenant_id: str, activo: bool | None = None) -> list[SedeEntry]:
        """Lista sedes con filtro opcional por activo."""
        return await self._sede.listar(tenant_id, activo)

    async def crear(
        self,
        nombre: str,
        direccion: str | None,
        telefonos: list[str],
        correos: list[str],
        portal_web: str | None,
        activo: bool,
        vigencia_desde: datetime,
        vigencia_hasta: datetime | None,
        usuario_id: int,
    ) -> SedeEntry:
        """Crea una sede y registra auditoría."""
        entrada = SedeEntry(
            nombre=nombre,
            direccion=direccion,
            telefonos=telefonos,
            correos=correos,
            portal_web=portal_web,
            activo=activo,
            vigencia_desde=vigencia_desde,
            vigencia_hasta=vigencia_hasta,
        )
        creada = await self._sede.crear(entrada, usuario_id)

        if self._audit:
            await self._audit.register(
                accion="crear",
                entidad="sedes",
                entidad_id=str(creada.id),
                usuario_id=usuario_id,
                datos_despues={"nombre": creada.nombre, "activo": creada.activo},
            )

        LOGGER.info("Sede creada: nombre=%s activo=%s", creada.nombre, creada.activo)
        await self._publicar(sede_a_documento(creada), usuario_id)
        return creada

    async def actualizar(
        self, sede_id: int, datos: dict[str, Any], usuario_id: int
    ) -> SedeEntry | None:
        """Actualiza una sede y registra auditoría."""
        actualizada = await self._sede.actualizar(sede_id, datos, usuario_id)

        if self._audit and actualizada:
            await self._audit.register(
                accion="editar",
                entidad="sedes",
                entidad_id=str(sede_id),
                usuario_id=usuario_id,
                datos_despues=datos,
            )

        if actualizada:
            await self._publicar(sede_a_documento(actualizada), usuario_id)
        return actualizada

    async def eliminar(
        self, sede_id: int, usuario_id: int, hard: bool = False
    ) -> bool:
        """Elimina una sede (definitivo si ``hard``) y registra auditoría."""
        resultado = await self._sede.eliminar(sede_id, usuario_id, hard=hard)

        if self._audit and resultado:
            await self._audit.register(
                accion="eliminar_definitivo" if hard else "eliminar",
                entidad="sedes",
                entidad_id=str(sede_id),
                usuario_id=usuario_id,
            )

        if resultado:
            if hard:
                await self._purgar(sede_id)
            else:
                await self._desactivar(sede_id)
        return resultado
