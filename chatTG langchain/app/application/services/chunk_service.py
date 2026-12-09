"""Servicio de aplicación para gestión de chunks de documentos."""

import logging
from typing import Any

from app.domain.entities.chunk import ChunkEntry, TipoChunk
from app.domain.ports.audit_port import AuditPort
from app.domain.ports.chunk_port import ChunkPort

LOGGER = logging.getLogger(__name__)


class ChunkService:
    """Caso de uso para gestión de chunks."""

    def __init__(self, chunk_port: ChunkPort, audit_port: AuditPort | None = None) -> None:
        self._chunk = chunk_port
        self._audit = audit_port

    async def listar(
        self,
        documento_id: str,
        solo_editado: bool | None = None,
        tipo: TipoChunk | None = None,
    ) -> list[ChunkEntry]:
        """Lista chunks de un documento con filtros opcionales."""
        return await self._chunk.listar(
            documento_id=documento_id,
            solo_editado=solo_editado,
            tipo=tipo,
        )

    async def obtener(self, chunk_id: int) -> ChunkEntry | None:
        """Obtiene un chunk por su ID."""
        return await self._chunk.obtener(chunk_id=chunk_id)

    async def crear(
        self,
        documento_id: str,
        indice: int,
        contenido: str,
        tipo: TipoChunk,
        usuario_id: int,
    ) -> ChunkEntry:
        """Crea un nuevo chunk y registra auditoría."""
        creada = await self._chunk.crear(
            documento_id=documento_id,
            indice=indice,
            contenido=contenido,
            tipo=tipo,
            usuario_id=usuario_id,
        )

        if self._audit:
            await self._audit.register(
                accion="crear",
                entidad="chunks",
                entidad_id=str(creada.id),
                usuario_id=usuario_id,
                datos_despues={"tipo": creada.tipo, "documento_id": creada.documento_id},
            )

        LOGGER.info("Chunk creado: id=%s documento=%s", creada.id, creada.documento_id)
        return creada

    async def actualizar(
        self,
        chunk_id: int,
        contenido: str | None = None,
        editado_en_panel: bool | None = None,
        version: int | None = None,
        usuario_id: int | None = None,
    ) -> ChunkEntry | None:
        """Actualiza un chunk y registra auditoría."""
        actualizada = await self._chunk.actualizar(
            chunk_id=chunk_id,
            contenido=contenido,
            editado_en_panel=editado_en_panel,
            version=version,
            usuario_id=usuario_id,
        )

        if self._audit and actualizada:
            datos: dict[str, Any] = {}
            if contenido is not None:
                datos["contenido"] = contenido
            if editado_en_panel is not None:
                datos["editado_en_panel"] = editado_en_panel
            if version is not None:
                datos["version"] = version

            await self._audit.register(
                accion="editar",
                entidad="chunks",
                entidad_id=str(chunk_id),
                usuario_id=usuario_id or 0,
                datos_despues=datos,
            )

        return actualizada

    async def eliminar(
        self, chunk_id: int, usuario_id: int, hard: bool = False
    ) -> bool:
        """Elimina un chunk (definitivo si ``hard``) y registra auditoría."""
        resultado = await self._chunk.eliminar(
            chunk_id=chunk_id, usuario_id=usuario_id, hard=hard
        )

        if self._audit and resultado:
            await self._audit.register(
                accion="eliminar_definitivo" if hard else "eliminar",
                entidad="chunks",
                entidad_id=str(chunk_id),
                usuario_id=usuario_id,
            )

        return resultado
