"""Puerto de gestión de chunks de documentos."""

from typing import Protocol

from app.domain.entities.chunk import ChunkEntry, TipoChunk


class ChunkPort(Protocol):
    """Contrato para gestión de chunks de documentos."""

    async def listar(
        self,
        documento_id: str,
        solo_editado: bool | None = None,
        tipo: TipoChunk | None = None,
    ) -> list[ChunkEntry]:
        """Lista chunks de un documento con filtros opcionales."""
        ...

    async def obtener(self, chunk_id: int) -> ChunkEntry | None:
        """Obtiene un chunk por su ID."""
        ...

    async def crear(
        self,
        documento_id: str,
        indice: int,
        contenido: str,
        tipo: TipoChunk,
        usuario_id: int,
    ) -> ChunkEntry:
        """Crea un nuevo chunk."""
        ...

    async def actualizar(
        self,
        chunk_id: int,
        contenido: str | None = None,
        editado_en_panel: bool | None = None,
        version: int | None = None,
        usuario_id: int | None = None,
    ) -> ChunkEntry | None:
        """Actualiza un chunk y maneja versionamiento."""
        ...

    async def eliminar(
        self, chunk_id: int, usuario_id: int, hard: bool = False
    ) -> bool:
        """Elimina un chunk; archiva por defecto o borra la fila si ``hard``."""
        ...
