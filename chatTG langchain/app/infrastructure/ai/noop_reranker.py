"""Implementación pasante del puerto de reranking para la Fase 1.

Permite mantener el contrato ``RerankerPort`` y el flujo desacoplado,
facilitando la sustitución por un reranker real en Fase 2 sin modificar el
orquestador (OCP/LSP).
"""

from app.domain.entities.chat import Chunk


class NoOpReranker:
    """Reranker sin operación que preserva el orden recibido.

    En Fase 1 la búsqueda híbrida ya entrega candidatos ordenados por RRF; esta
    implementación actúa como pass-through y solo aplica el límite solicitado.

    Attributes:
        None: No mantiene estado ni dependencias externas.
    """

    async def rerank(self, query: str, chunks: list[Chunk], limit: int) -> list[Chunk]:
        """Retorna los primeros ``limit`` fragmentos sin reordenar.

        Args:
            query (str): Consulta ciudadana (no utilizada en Fase 1).
            chunks (list[Chunk]): Fragmentos candidatos ya recuperados.
            limit (int): Cantidad máxima de fragmentos a devolver.

        Returns:
            list[Chunk]: Subconjunto de fragmentos preservando el orden original.

        Raises:
            ValueError: Si ``limit`` es menor que 1.

        Example:
            >>> await NoOpReranker().rerank("traspaso", chunks, 6)
        """
        if limit < 1:
            raise ValueError("limit debe ser mayor o igual a 1.")
        return chunks[:limit]
