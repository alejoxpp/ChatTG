"""Servicio de aplicación para gestión de canales de atención."""

import logging
from datetime import datetime
from typing import Any

from app.application.services.knowledge_render import canal_a_documento
from app.domain.entities.knowledge import KnowledgeDocument
from app.domain.entities.sede_canal_aviso import CanalEntry, TipoCanal
from app.domain.ports.audit_port import AuditPort
from app.domain.ports.canal_port import CanalPort
from app.domain.ports.knowledge_sync_port import KnowledgeSyncPort

LOGGER = logging.getLogger(__name__)


class CanalService:
    """Caso de uso para gestión de canales."""

    def __init__(
        self,
        canal_port: CanalPort,
        audit_port: AuditPort | None = None,
        knowledge_port: KnowledgeSyncPort | None = None,
    ) -> None:
        self._canal = canal_port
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
            await self._knowledge.deactivate("canales", entidad_id)
        except Exception:  # noqa: BLE001
            LOGGER.exception("No se pudo desactivar el canal %s", entidad_id)

    async def _purgar(self, entidad_id: int) -> None:
        if self._knowledge is None:
            return
        try:
            await self._knowledge.purge("canales", entidad_id)
        except Exception:  # noqa: BLE001
            LOGGER.exception("No se pudo purgar el canal %s", entidad_id)

    async def listar(
        self,
        tenant_id: str,
        activo: bool | None = None,
        tipo: TipoCanal | None = None,
    ) -> list[CanalEntry]:
        """Lista canales con filtros opcionales."""
        return await self._canal.listar(tenant_id, activo, tipo)

    async def crear(
        self,
        tipo: TipoCanal,
        valor: str,
        activo: bool,
        vigencia_desde: datetime,
        vigencia_hasta: datetime | None,
        usuario_id: int,
    ) -> CanalEntry:
        """Crea un canal y registra auditoría."""
        entrada = CanalEntry(
            tipo=tipo,
            valor=valor,
            activo=activo,
            vigencia_desde=vigencia_desde,
            vigencia_hasta=vigencia_hasta,
        )
        creada = await self._canal.crear(entrada, usuario_id)

        if self._audit:
            await self._audit.register(
                accion="crear",
                entidad="canales",
                entidad_id=str(creada.id),
                usuario_id=usuario_id,
                datos_despues={"tipo": creada.tipo, "valor": creada.valor},
            )

        LOGGER.info("Canal creado: tipo=%s valor=%s", creada.tipo, creada.valor)
        await self._publicar(canal_a_documento(creada), usuario_id)
        return creada

    async def actualizar(
        self, canal_id: int, datos: dict[str, Any], usuario_id: int
    ) -> CanalEntry | None:
        """Actualiza un canal y registra auditoría."""
        actualizada = await self._canal.actualizar(canal_id, datos, usuario_id)

        if self._audit and actualizada:
            await self._audit.register(
                accion="editar",
                entidad="canales",
                entidad_id=str(canal_id),
                usuario_id=usuario_id,
                datos_despues=datos,
            )

        if actualizada:
            await self._publicar(canal_a_documento(actualizada), usuario_id)
        return actualizada

    async def eliminar(
        self, canal_id: int, usuario_id: int, hard: bool = False
    ) -> bool:
        """Elimina un canal (definitivo si ``hard``) y registra auditoría."""
        resultado = await self._canal.eliminar(canal_id, usuario_id, hard=hard)

        if self._audit and resultado:
            await self._audit.register(
                accion="eliminar_definitivo" if hard else "eliminar",
                entidad="canales",
                entidad_id=str(canal_id),
                usuario_id=usuario_id,
            )

        if resultado:
            if hard:
                await self._purgar(canal_id)
            else:
                await self._desactivar(canal_id)
        return resultado
