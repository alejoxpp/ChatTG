"""Repositorio de chunks sobre la tabla document_chunks en PostgreSQL.

Mapea la tabla real `document_chunks` (chunk_id, doc_fuente, contenido_markdown,
tipo_chunk, ...) a la entidad de dominio `ChunkEntry`. Gestiona el versionado,
la bandera `editado_en_panel` y el archivado lógico.
"""

import json
import logging
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import text

from app.core.config import get_settings
from app.domain.entities.chunk import ChunkEntry, TipoChunk
from app.domain.ports.chunk_port import ChunkPort
from app.infrastructure.database.connection import create_database_engine

LOGGER = logging.getLogger(__name__)

_TENANT_POR_DEFECTO = "giron"
_EMBEDDING_DIM = 1024


class ChunkRepositoryAdapter(ChunkPort):
    """Persistencia de chunks en la tabla document_chunks."""

    def __init__(self) -> None:
        self._settings = get_settings()
        self._engine = create_database_engine(self._settings)

    @staticmethod
    def _embedding_cero() -> str:
        """Genera un vector cero de 1024 dimensiones como texto pgvector."""
        return "[" + ",".join(["0"] * _EMBEDDING_DIM) + "]"

    _SELECT = (
        "SELECT chunk_id AS id, doc_fuente AS documento_id, "
        "COALESCE((metadata->>'indice')::int, 0) AS indice, "
        "contenido_markdown AS contenido, tipo_chunk AS tipo, "
        "editado_en_panel, version, created_at AS creado_en, "
        "COALESCE((metadatos_editor->>'actualizado_en')::timestamptz, created_at) "
        "AS actualizado_en "
        "FROM document_chunks"
    )

    async def listar(
        self,
        documento_id: str,
        solo_editado: bool | None = None,
        tipo: TipoChunk | None = None,
    ) -> list[ChunkEntry]:
        condiciones = ["doc_fuente = :documento_id", "estado_publicacion <> 'archivado'"]
        params: dict[str, Any] = {"documento_id": documento_id}
        if solo_editado is not None:
            condiciones.append("editado_en_panel = :solo_editado")
            params["solo_editado"] = solo_editado
        if tipo is not None:
            condiciones.append("tipo_chunk = :tipo")
            params["tipo"] = tipo
        where_clause = " AND ".join(condiciones)

        async with self._engine.connect() as conn:
            rows = await conn.execute(
                text(
                    f"{self._SELECT} WHERE {where_clause} "
                    f"ORDER BY COALESCE((metadata->>'indice')::int, 0), chunk_id"
                ),
                params,
            )
            result_rows = rows.fetchall()

        return [self._row_to_entry(row) for row in result_rows]

    async def obtener(self, chunk_id: int) -> ChunkEntry | None:
        async with self._engine.connect() as conn:
            result = await conn.execute(
                text(f"{self._SELECT} WHERE chunk_id = :chunk_id"),
                {"chunk_id": chunk_id},
            )
            row = result.fetchone()

        if not row:
            return None
        return self._row_to_entry(row)

    async def crear(
        self,
        documento_id: str,
        indice: int,
        contenido: str,
        tipo: TipoChunk,
        usuario_id: int,
    ) -> ChunkEntry:
        metadata = json.dumps({"indice": indice})
        async with self._engine.begin() as conn:
            result = await conn.execute(
                text(
                    "INSERT INTO document_chunks ("
                    "tenant_id, vigencia, vigencia_activa, doc_fuente, tipo_chunk, "
                    "contenido_markdown, embedding, metadata, version, "
                    "editado_en_panel, estado_publicacion, metadatos_editor, created_at"
                    ") VALUES ("
                    ":tenant_id, :vigencia, TRUE, :documento_id, :tipo, "
                    ":contenido, CAST(:embedding AS vector), CAST(:metadata AS jsonb), "
                    "1, FALSE, 'borrador', CAST(:metadatos_editor AS jsonb), :creado_en"
                    ") RETURNING chunk_id"
                ),
                {
                    "tenant_id": _TENANT_POR_DEFECTO,
                    "vigencia": datetime.now(UTC).year,
                    "documento_id": documento_id,
                    "tipo": tipo,
                    "contenido": contenido,
                    "embedding": self._embedding_cero(),
                    "metadata": metadata,
                    "metadatos_editor": "{}",
                    "creado_en": datetime.now(UTC),
                },
            )
            new_id = result.scalar_one()

        creado = await self.obtener(new_id)
        if not creado:
            raise RuntimeError("No se pudo crear el chunk")
        return creado

    async def actualizar(
        self,
        chunk_id: int,
        contenido: str | None = None,
        editado_en_panel: bool | None = None,
        version: int | None = None,
        usuario_id: int | None = None,
    ) -> ChunkEntry | None:
        set_parts = []
        params: dict[str, Any] = {"chunk_id": chunk_id}

        if contenido is not None:
            set_parts.append("contenido_markdown = :contenido")
            params["contenido"] = contenido
        if editado_en_panel is not None:
            set_parts.append("editado_en_panel = :editado_en_panel")
            params["editado_en_panel"] = editado_en_panel
        if version is not None:
            set_parts.append("version = :version")
            params["version"] = version

        if not set_parts:
            return None

        set_parts.append(
            "metadatos_editor = jsonb_set("
            "COALESCE(metadatos_editor, '{}'::jsonb), '{actualizado_en}', "
            "to_jsonb(CAST(:actualizado_en AS text)))"
        )
        params["actualizado_en"] = datetime.now(UTC).isoformat()

        set_clause = ", ".join(set_parts)
        async with self._engine.begin() as conn:
            result = await conn.execute(
                text(
                    f"UPDATE document_chunks SET {set_clause} "
                    f"WHERE chunk_id = :chunk_id AND estado_publicacion <> 'archivado' "
                    f"RETURNING chunk_id"
                ),
                params,
            )
            row = result.fetchone()

        if not row:
            return None
        return await self.obtener(chunk_id)

    async def eliminar(self, chunk_id: int, usuario_id: int, hard: bool = False) -> bool:
        async with self._engine.begin() as conn:
            if hard:
                result = await conn.execute(
                    text("DELETE FROM document_chunks WHERE chunk_id = :chunk_id"),
                    {"chunk_id": chunk_id},
                )
            else:
                result = await conn.execute(
                    text(
                        "UPDATE document_chunks SET estado_publicacion = 'archivado', "
                        "vigencia_activa = FALSE "
                        "WHERE chunk_id = :chunk_id AND estado_publicacion <> 'archivado'"
                    ),
                    {"chunk_id": chunk_id},
                )
            return result.rowcount > 0

    def _row_to_entry(self, row: Any) -> ChunkEntry:
        return ChunkEntry(
            id=row[0],
            documento_id=row[1],
            indice=row[2],
            contenido=row[3],
            tipo=row[4],
            editado_en_panel=row[5],
            version=row[6],
            creado_en=row[7],
            actualizado_en=row[8],
        )
