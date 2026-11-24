"""Búsqueda híbrida en PostgreSQL/pgvector con fusión RRF y filtros multi-tenant.

Implementa el puerto ``HybridRetrieverPort`` combinando recuperación vectorial
(densa) y léxica (tsvector español) con aislamiento obligatorio por tenant y
vigencia, priorizando el trámite detectado cuando está disponible.

Utiliza SQLAlchemy para conexión al motor de base de datos, que es más
estable en el entorno actual que asyncpg directo.
"""

import logging

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.exceptions import DatabaseConnectionError
from app.domain.entities.chat import Chunk
from app.domain.ports.retriever_port import EMBEDDING_DIMENSION, QueryEmbeddingPort

LOGGER = logging.getLogger(__name__)

HYBRID_SEARCH_SQL = text(
    """
    WITH scoped AS (
        SELECT id AS chunk_id, tenant_id, doc_fuente, tipo_chunk, contenido_markdown,
               metadata, embedding,
               1 - (embedding <=> CAST(:embedding AS vector)) AS similarity
        FROM document_chunks
        WHERE tenant_id IN ('nacional', :tenant_id)
          AND vigencia_activa = true
          AND (
              :tramite IS NULL
              OR metadata ->> 'tramite' IS NULL
              OR metadata ->> 'tramite' = :tramite
          )
    ),
    dense_ranked AS (
        SELECT chunk_id, ROW_NUMBER() OVER (ORDER BY similarity DESC) AS position
        FROM scoped
        WHERE similarity >= :min_similarity
        ORDER BY similarity DESC
        LIMIT 30
    ),
    lexical_ranked AS (
        SELECT d.id AS chunk_id,
               ts_rank_cd(d.tsv_contenido, plainto_tsquery('spanish', :query)) AS lexical_score,
               ROW_NUMBER() OVER (
                   ORDER BY ts_rank_cd(d.tsv_contenido, plainto_tsquery('spanish', :query)) DESC
               ) AS position
        FROM document_chunks AS d
        WHERE d.tenant_id IN ('nacional', :tenant_id)
          AND d.vigencia_activa = true
          AND (
              :tramite IS NULL
              OR d.metadata ->> 'tramite' IS NULL
              OR d.metadata ->> 'tramite' = :tramite
          )
          AND d.tsv_contenido @@ plainto_tsquery('spanish', :query)
        ORDER BY ts_rank_cd(d.tsv_contenido, plainto_tsquery('spanish', :query)) DESC
        LIMIT 30
    ),
    fused AS (
        SELECT COALESCE(v.chunk_id, l.chunk_id) AS chunk_id,
               COALESCE(l.lexical_score, 0.0) AS lexical_score,
               COALESCE(1.0 / (60 + v.position), 0)
                   + COALESCE(1.0 / (60 + l.position), 0) AS rrf_score
        FROM dense_ranked AS v
        FULL OUTER JOIN lexical_ranked AS l ON l.chunk_id = v.chunk_id
    )
    SELECT s.chunk_id, s.tenant_id, s.doc_fuente, s.tipo_chunk,
           s.contenido_markdown, s.metadata, s.similarity, f.rrf_score, f.lexical_score
    FROM fused AS f
    JOIN scoped AS s ON s.chunk_id = f.chunk_id
    WHERE s.similarity >= :min_similarity OR f.lexical_score >= :min_lexical_score
    ORDER BY
        CASE WHEN :tramite IS NOT NULL AND s.metadata ->> 'tramite' = :tramite
             THEN 0 ELSE 1 END,
        f.rrf_score DESC,
        s.similarity DESC
    LIMIT :limit
    """
)


class PgVectorHybridRetriever:
    """Recuperador híbrido que consulta PostgreSQL con pgvector y RRF.

    Aplica de forma obligatoria el filtro multi-tenant ``('nacional', tenant)``,
    considera solo documentos con vigencia activa, prioriza coincidencias por
    ``metadata->>'tramite'`` y descarta resultados bajo el umbral coseno.

    Utiliza SQLAlchemy Engine para conexiones, que es más estable en este
    entorno que asyncpg directo.

    Attributes:
        _engine (AsyncEngine): Motor asíncrono de SQLAlchemy para consultas.
        _embedding (QueryEmbeddingPort): Proveedor de embeddings de consulta.
        _min_similarity (float): Umbral mínimo de similitud coseno.
        _min_lexical_score (float): Umbral mínimo de relevancia léxica.
    """

    def __init__(
        self,
        engine: AsyncEngine,
        embedding: QueryEmbeddingPort,
        min_similarity: float,
        min_lexical_score: float = 0.01,
    ) -> None:
        """Inicializa el recuperador con sus dependencias de infraestructura.

        Args:
            engine (AsyncEngine): Motor asíncrono conectado a PostgreSQL.
            embedding (QueryEmbeddingPort): Puerto para generar embeddings.
            min_similarity (float): Umbral coseno mínimo para evidencia útil.
            min_lexical_score (float): Umbral léxico mínimo para coincidencias de texto.

        Returns:
            None: Construye la instancia del recuperador.

        Raises:
            ValueError: Si ``min_similarity`` o ``min_lexical_score`` están fuera de rango.

        Example:
            >>> PgVectorHybridRetriever(engine, embedding, 0.35, 0.01)
        """
        if not 0.0 <= min_similarity <= 1.0:
            raise ValueError("min_similarity debe estar entre 0.0 y 1.0.")
        if min_lexical_score < 0.0:
            raise ValueError("min_lexical_score debe ser mayor o igual a 0.0.")
        self._engine = engine
        self._embedding = embedding
        self._min_similarity = min_similarity
        self._min_lexical_score = min_lexical_score

    async def retrieve(
        self, tenant_id: str, query: str, tramite: str | None, limit: int
    ) -> list[Chunk]:
        """Ejecuta búsqueda híbrida aislada por organismo de tránsito.

        Genera el embedding de la consulta, fusiona candidatos densos y léxicos
        mediante RRF y retorna como máximo ``limit`` fragmentos elegibles.

        Args:
            tenant_id (str): Identificador de la sede (ej. ``giron``).
            query (str): Consulta ciudadana previamente sanitizada/reescrita.
            tramite (str | None): Trámite detectado para priorizar resultados.
            limit (int): Cantidad máxima de fragmentos (1 a 6 en Fase 1).

        Returns:
            list[Chunk]: Fragmentos oficiales ordenados por relevancia RRF.

        Raises:
            ValueError: Si ``tenant_id`` está vacío, ``limit`` es inválido o el
                embedding no tiene 1024 dimensiones.
            DatabaseConnectionError: Si falla la consulta o el proveedor de
                embeddings.

        Example:
            >>> chunks = await retriever.retrieve("giron", "requisitos traspaso", "traspaso", 6)
        """
        if not tenant_id.strip():
            raise ValueError("tenant_id no puede estar vacío.")
        if not 1 <= limit <= 6:
            raise ValueError("El límite de recuperación debe estar entre 1 y 6.")
        try:
            vector = await self._embedding.embed_query(query)
            if len(vector) != EMBEDDING_DIMENSION:
                raise ValueError(
                    f"El modelo de embeddings debe producir vectores de "
                    f"{EMBEDDING_DIMENSION} dimensiones."
                )
            async with self._engine.connect() as connection:
                result = await connection.execute(
                    HYBRID_SEARCH_SQL,
                    {
                        "embedding": "[" + ",".join(str(value) for value in vector) + "]",
                        "tenant_id": tenant_id,
                        "tramite": tramite,
                        "query": query,
                        "min_similarity": self._min_similarity,
                        "min_lexical_score": self._min_lexical_score,
                        "limit": limit,
                    },
                )
                rows = result.mappings().all()
            chunks: list[Chunk] = []
            for row in rows:
                meta = dict(row["metadata"] or {})
                rrf = float(row["rrf_score"])
                lex = float(row["lexical_score"])
                meta["rrf_score"] = rrf
                meta["lexical_score"] = lex
                chunks.append(
                    Chunk(
                        chunk_id=int(row["chunk_id"]),
                        tenant_id=str(row["tenant_id"]),
                        content=str(row["contenido_markdown"]),
                        source=str(row["doc_fuente"]),
                        chunk_type=row["tipo_chunk"],
                        similarity=float(row["similarity"]),
                        rrf_score=rrf,
                        lexical_score=lex,
                        metadata=meta,
                    )
                )
            return chunks
        except ValueError:
            raise
        except SQLAlchemyError as error:
            LOGGER.exception("Falló la recuperación híbrida para tenant=%s", tenant_id)
            raise DatabaseConnectionError("No fue posible consultar la base documental.") from error
        except Exception as error:
            LOGGER.exception("Falló la generación/consulta de embeddings para tenant=%s", tenant_id)
            raise DatabaseConnectionError("No fue posible consultar la base documental.") from error