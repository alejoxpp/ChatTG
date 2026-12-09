"""Sincroniza entidades del CRUD con la base documental ``document_chunks``.

Al crear, editar o eliminar una fila desde el panel de administración, este
adaptador refleja el cambio en la tabla que consume el recuperador híbrido del
chat: genera contenido indexable, calcula el embedding y publica/archiva el
fragmento según corresponda.

El vínculo entre la fila de negocio y su fragmento se guarda en
``metadata.entidad``/``metadata.entidad_id`` para permitir actualizaciones y
bajas idempotentes.
"""

import json
import logging
import math
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.config import get_settings
from app.domain.entities.knowledge import KnowledgeDocument
from app.domain.ports.knowledge_sync_port import KnowledgeSyncPort
from app.domain.ports.retriever_port import EMBEDDING_DIMENSION, QueryEmbeddingPort
from app.infrastructure.database.connection import create_database_engine

LOGGER = logging.getLogger(__name__)


class KnowledgeSyncRepositoryAdapter(KnowledgeSyncPort):
    """Publica entidades del CRUD como chunks recuperables por el chat."""

    def __init__(
        self,
        embedding_provider: QueryEmbeddingPort | None = None,
        engine: AsyncEngine | None = None,
    ) -> None:
        self._settings = get_settings()
        self._engine = engine or create_database_engine(self._settings)
        self._embedding = embedding_provider

    @staticmethod
    def _embedding_cero() -> str:
        return "[" + ",".join(["0"] * EMBEDDING_DIMENSION) + "]"

    async def _vector(self, texto: str) -> str:
        """Calcula el embedding del contenido o cae a vector cero."""
        if self._embedding is None:
            return self._embedding_cero()
        try:
            vector = await self._embedding.embed_query(texto)
        except Exception:  # noqa: BLE001 - el chat no debe romper el guardado
            LOGGER.exception("Embedding no disponible; se publica con vector cero")
            return self._embedding_cero()

        if len(vector) != EMBEDDING_DIMENSION or not all(
            math.isfinite(valor) for valor in vector
        ):
            LOGGER.warning("Embedding inválido; se publica con vector cero")
            return self._embedding_cero()
        return json.dumps(vector, separators=(",", ":"))

    @staticmethod
    def _metadata_json(documento: KnowledgeDocument) -> str:
        metadata: dict[str, Any] = {
            **documento.metadata,
            "entidad": documento.entidad,
            "entidad_id": documento.entidad_id,
            "origen": documento.metadata.get("origen", "panel"),
        }
        return json.dumps(metadata, ensure_ascii=False)

    async def upsert(self, documento: KnowledgeDocument, usuario_id: int) -> None:
        """Crea o actualiza (y publica) el chunk asociado a la entidad."""
        embedding = await self._vector(documento.contenido)
        vigencia = documento.vigencia or datetime.now(UTC).year
        metadata = self._metadata_json(documento)
        ahora = datetime.now(UTC)
        metadatos_editor = json.dumps(
            {"actualizado_en": ahora.isoformat(), "usuario_id": usuario_id},
            ensure_ascii=False,
        )
        estado = "publicado" if documento.activo else "archivado"

        async with self._engine.begin() as conn:
            existente = await conn.execute(
                text(
                    "SELECT chunk_id FROM document_chunks "
                    "WHERE metadata->>'entidad' = :entidad "
                    "AND metadata->>'entidad_id' = :entidad_id "
                    "ORDER BY chunk_id LIMIT 1"
                ),
                {
                    "entidad": documento.entidad,
                    "entidad_id": str(documento.entidad_id),
                },
            )
            fila = existente.fetchone()

            if fila is None:
                await conn.execute(
                    text(
                        "INSERT INTO document_chunks (tenant_id, vigencia, "
                        "vigencia_activa, doc_fuente, tipo_chunk, contenido_markdown, "
                        "embedding, metadata, version, editado_en_panel, "
                        "estado_publicacion, publicado_en, metadatos_editor, created_at) "
                        "VALUES (:tenant_id, :vigencia, :activo, :doc_fuente, :tipo, "
                        ":contenido, CAST(:embedding AS vector), "
                        "CAST(:metadata AS jsonb), 1, TRUE, :estado, :publicado_en, "
                        "CAST(:metadatos_editor AS jsonb), :creado_en)"
                    ),
                    {
                        "tenant_id": documento.tenant_id,
                        "vigencia": vigencia,
                        "activo": documento.activo,
                        "doc_fuente": documento.doc_fuente,
                        "tipo": documento.tipo_chunk,
                        "contenido": documento.contenido,
                        "embedding": embedding,
                        "metadata": metadata,
                        "estado": estado,
                        "publicado_en": ahora if documento.activo else None,
                        "metadatos_editor": metadatos_editor,
                        "creado_en": ahora,
                    },
                )
                return

            await conn.execute(
                text(
                    "UPDATE document_chunks SET vigencia = :vigencia, "
                    "vigencia_activa = :activo, doc_fuente = :doc_fuente, "
                    "tipo_chunk = :tipo, contenido_markdown = :contenido, "
                    "embedding = CAST(:embedding AS vector), "
                    "metadata = CAST(:metadata AS jsonb), "
                    "version = version + 1, editado_en_panel = TRUE, "
                    "estado_publicacion = :estado, "
                    "publicado_en = CASE WHEN CAST(:activo AS boolean) "
                    "THEN :publicado_en ELSE publicado_en END, "
                    "archivado_en = CASE WHEN CAST(:activo AS boolean) "
                    "THEN CAST(NULL AS timestamptz) "
                    "ELSE CAST(:archivado_en AS timestamptz) END, "
                    "metadatos_editor = CAST(:metadatos_editor AS jsonb) "
                    "WHERE chunk_id = :chunk_id"
                ),
                {
                    "chunk_id": fila[0],
                    "vigencia": vigencia,
                    "activo": documento.activo,
                    "doc_fuente": documento.doc_fuente,
                    "tipo": documento.tipo_chunk,
                    "contenido": documento.contenido,
                    "embedding": embedding,
                    "metadata": metadata,
                    "estado": estado,
                    "publicado_en": ahora,
                    "archivado_en": ahora,
                    "metadatos_editor": metadatos_editor,
                },
            )

    async def deactivate(self, entidad: str, entidad_id: int) -> None:
        """Archiva el chunk para que el chat deje de recuperarlo."""
        async with self._engine.begin() as conn:
            await conn.execute(
                text(
                    "UPDATE document_chunks SET estado_publicacion = 'archivado', "
                    "vigencia_activa = FALSE, archivado_en = :archivado_en "
                    "WHERE metadata->>'entidad' = :entidad "
                    "AND metadata->>'entidad_id' = :entidad_id"
                ),
                {
                    "entidad": entidad,
                    "entidad_id": str(entidad_id),
                    "archivado_en": datetime.now(UTC),
                },
            )

    async def purge(self, entidad: str, entidad_id: int) -> None:
        """Elimina físicamente el chunk asociado a la entidad."""
        async with self._engine.begin() as conn:
            await conn.execute(
                text(
                    "DELETE FROM document_chunks "
                    "WHERE metadata->>'entidad' = :entidad "
                    "AND metadata->>'entidad_id' = :entidad_id"
                ),
                {"entidad": entidad, "entidad_id": str(entidad_id)},
            )
