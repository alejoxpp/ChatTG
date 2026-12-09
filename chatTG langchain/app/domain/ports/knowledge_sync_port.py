"""Puerto de sincronización de la base documental del chat.

Permite que los servicios del CRUD reflejen altas, cambios y bajas en la tabla
``document_chunks`` que consume el recuperador híbrido del chatbot.
"""

from typing import Protocol

from app.domain.entities.knowledge import KnowledgeDocument


class KnowledgeSyncPort(Protocol):
    """Contrato para reflejar cambios del CRUD en ``document_chunks``."""

    async def upsert(self, documento: KnowledgeDocument, usuario_id: int) -> None:
        """Crea o actualiza el chunk asociado a la entidad."""
        ...

    async def deactivate(self, entidad: str, entidad_id: int) -> None:
        """Oculta del chat el chunk asociado (baja lógica)."""
        ...

    async def purge(self, entidad: str, entidad_id: int) -> None:
        """Elimina definitivamente el chunk asociado (baja física)."""
        ...
