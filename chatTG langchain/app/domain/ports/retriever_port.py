"""Contratos para embeddings, recuperación híbrida y reranking.

Define los puertos necesarios para la búsqueda híbrida (vectorial + léxica)
con aislamiento multi-tenant y la estrategia de reranking intercambiable
(Open/Closed y Liskov).
"""

from typing import Protocol

from app.domain.entities.chat import Chunk

EMBEDDING_DIMENSION = 1024


class QueryEmbeddingPort(Protocol):
    """Contrato para generar vectores de consulta compatibles con pgvector.

    Responsabilidad única (SRP): producir embeddings de consulta con la
    dimensionalidad esperada por la base documental.

    Attributes:
        None: La interfaz no impone estado interno.
    """

    async def embed_query(self, query: str) -> list[float]:
        """Genera el embedding de una consulta sanitizada.

        Args:
            query (str): Consulta ciudadana sanitizada y/o reescrita.

        Returns:
            list[float]: Vector de 1024 dimensiones para búsqueda coseno.

        Raises:
            RuntimeError: Si el proveedor de embeddings no está disponible.

        Example:
            >>> await embedding.embed_query("requisitos traspaso automovil")
        """
        ...


class HybridRetrieverPort(Protocol):
    """Contrato para recuperación híbrida con filtros obligatorios de tenant.

    Responsabilidad única (SRP): recuperar fragmentos oficiales aplicando
    aislamiento multi-tenant, vigencia y priorización por trámite.

    Attributes:
        None: La interfaz no impone estado interno.
    """

    async def retrieve(
        self,
        tenant_id: str,
        query: str,
        tramite: str | None,
        limit: int,
        include_tariffs: bool = True,
        prioritize_tariffs: bool = False,
        vehicle_class: str | None = None,
        sub_intent: str | None = None,
    ) -> list[Chunk]:
        """Recupera fragmentos fusionados por RRF para una sede de tránsito.

        Args:
            tenant_id (str): Identificador de la sede activa (ej. ``giron``).
            query (str): Consulta sanitizada y contextualizada.
            tramite (str | None): Trámite detectado para priorizar/filtrar.
            limit (int): Número máximo de fragmentos a devolver (Top-6 en Fase 1).

        Returns:
            list[Chunk]: Fragmentos ordenados por relevancia para grounding.

        Raises:
            ValueError: Si ``tenant_id`` está vacío o ``limit`` es inválido.
            RuntimeError: Si falla el acceso al repositorio documental.

        Example:
            >>> await retriever.retrieve("giron", "requisitos traspaso", "traspaso", 6)
        """
        ...


class RerankerPort(Protocol):
    """Contrato sustituible para reordenar candidatos recuperados.

    Responsabilidad única (SRP): ajustar el orden de candidatos sin cambiar su
    representación ni realizar recuperación. En Fase 1 se usa ``NoOpReranker``.

    Attributes:
        None: La interfaz no impone estado interno.
    """

    async def rerank(self, query: str, chunks: list[Chunk], limit: int) -> list[Chunk]:
        """Reordena fragmentos recuperados según la consulta.

        Args:
            query (str): Consulta ciudadana sanitizada.
            chunks (list[Chunk]): Candidatos devueltos por el retriever.
            limit (int): Cantidad máxima de fragmentos a conservar.

        Returns:
            list[Chunk]: Fragmentos reordenados y acotados al límite solicitado.

        Raises:
            ValueError: Si ``limit`` es menor que 1.

        Example:
            >>> await reranker.rerank("traspaso", chunks, 6)
        """
        ...