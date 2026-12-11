"""Servicio de aplicación para gestión de avisos."""

import logging
from datetime import datetime
from typing import Any

from app.application.services.knowledge_render import aviso_a_documento
from app.domain.entities.knowledge import KnowledgeDocument
from app.domain.entities.sede_canal_aviso import AvisoEntry
from app.domain.ports.audit_port import AuditPort
from app.domain.ports.aviso_port import AvisoPort
from app.domain.ports.knowledge_sync_port import KnowledgeSyncPort

LOGGER = logging.getLogger(__name__)


class AvisoService:
    """Caso de uso para gestión de avisos."""

    def __init__(
        self,
        aviso_port: AvisoPort,
        audit_port: AuditPort | None = None,
        knowledge_port: KnowledgeSyncPort | None = None,
    ) -> None:
        self._aviso = aviso_port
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
            await self._knowledge.deactivate("avisos", entidad_id)
        except Exception:  # noqa: BLE001
            LOGGER.exception("No se pudo desactivar el aviso %s", entidad_id)

    async def _purgar(self, entidad_id: int) -> None:
        if self._knowledge is None:
            return
        try:
            await self._knowledge.purge("avisos", entidad_id)
        except Exception:  # noqa: BLE001
            LOGGER.exception("No se pudo purgar el aviso %s", entidad_id)

    async def listar(
        self,
        tenant_id: str,
        activo: bool | None = None,
        fecha: str | None = None,
    ) -> list[AvisoEntry]:
        """Lista avisos con filtros opcionales por activo y fecha."""
        return await self._aviso.listar(tenant_id, activo, fecha)

    async def crear(
        self,
        titulo: str,
        contenido: str,
        tipo: str,
        fecha_inicio: datetime,
        fecha_fin: datetime,
        canales: list[str],
        activo: bool,
        usuario_id: int,
    ) -> AvisoEntry:
        """Crea un aviso y registra auditoría."""
        entrada = AvisoEntry(
            titulo=titulo,
            contenido=contenido,
            tipo=tipo,
            fecha_inicio=fecha_inicio,
            fecha_fin=fecha_fin,
            canales=canales,
            activo=activo,
        )
        creada = await self._aviso.crear(entrada, usuario_id)

        if self._audit:
            await self._audit.register(
                accion="crear",
                entidad="avisos",
                entidad_id=str(creada.id),
                usuario_id=usuario_id,
                datos_despues={"titulo": creada.titulo, "tipo": creada.tipo},
            )

        LOGGER.info("Aviso creado: titulo=%s tipo=%s", creada.titulo, creada.tipo)
        await self._publicar(aviso_a_documento(creada), usuario_id)
        return creada

    async def actualizar(
        self, aviso_id: int, datos: dict[str, Any], usuario_id: int
    ) -> AvisoEntry | None:
        """Actualiza un aviso y registra auditoría."""
        actualizada = await self._aviso.actualizar(aviso_id, datos, usuario_id)

        if self._audit and actualizada:
            await self._audit.register(
                accion="editar",
                entidad="avisos",
                entidad_id=str(aviso_id),
                usuario_id=usuario_id,
                datos_despues=datos,
            )

        if actualizada:
            await self._publicar(aviso_a_documento(actualizada), usuario_id)
        return actualizada

    async def eliminar(
        self, aviso_id: int, usuario_id: int, hard: bool = False
    ) -> bool:
        """Elimina un aviso (definitivo si ``hard``) y registra auditoría."""
        resultado = await self._aviso.eliminar(aviso_id, usuario_id, hard=hard)

        if self._audit and resultado:
            await self._audit.register(
                accion="eliminar_definitivo" if hard else "eliminar",
                entidad="avisos",
                entidad_id=str(aviso_id),
                usuario_id=usuario_id,
            )

        if resultado:
            if hard:
                await self._purgar(aviso_id)
            else:
                await self._desactivar(aviso_id)
        return resultado
