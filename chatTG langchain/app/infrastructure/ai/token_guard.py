"""Utilidad pura para el control y recorte de presupuesto de tokens en RAG.

Garantiza que la entrada compuesta al modelo de generación no supere el techo
configurado (~3.800 tokens), aplicando una prioridad estricta de preservación:
1. Nunca recortar: System prompt anti-alucinación, consulta actual y tenant.
2. Nivel 1: Recortar los mensajes más antiguos de la ventana deslizante.
3. Nivel 2: Descartar progresivamente los chunks de menor relevancia (Top-6).
"""

import logging
from collections.abc import Sequence

from app.domain.entities.chat import ChatTurn, Chunk

LOGGER = logging.getLogger(__name__)


def estimate_tokens(text: str) -> int:
    """Calcula una estimación conservadora de tokens para texto en español.

    Aproximación empírica estándar: ~3.2 caracteres por token para texto técnico.

    Args:
        text (str): Cadena de texto a evaluar.

    Returns:
        int: Estimación de tokens (0 si el texto es vacío).

    Example:
        >>> estimate_tokens("Resolución 12379")
        5
    """
    cleaned = text.strip()
    if not cleaned:
        return 0
    return max(1, int(len(cleaned) / 3.2))


def format_chunks_block(chunks: Sequence[Chunk]) -> str:
    """Formatea la lista de fragmentos con sus metadatos de trazabilidad.

    Args:
        chunks (Sequence[Chunk]): Fragmentos oficiales a formatear.

    Returns:
        str: Bloque de texto listo para inyectar en el contexto del prompt.
    """
    return "\n\n".join(
        f"[Fuente: {chunk.source}; tipo: {chunk.chunk_type}; tenant: {chunk.tenant_id}]\n"
        f"{chunk.content}"
        for chunk in chunks
    )


def apply_rag_token_budget(
    system_prompt: str,
    query: str,
    tenant_id: str,
    summary: str,
    turns: Sequence[ChatTurn],
    chunks: Sequence[Chunk],
    max_tokens: int = 3800,
) -> tuple[tuple[ChatTurn, ...], str, int]:
    """Aplica recorte controlado priorizado para no exceder el presupuesto de tokens.

    Prioridad estricta:
    1. Base inmutable: ``system_prompt``, ``query``, ``tenant_id`` y ``summary``.
    2. Nivel 1: Si se supera el presupuesto, se descartan los turnos más antiguos
       de ``turns``, preservando los más recientes.
    3. Nivel 2: Si aún se supera el presupuesto, se descartan chunks desde el
       final (menor ranking RRF), o se trunca el último restante.

    Args:
        system_prompt (str): Instrucciones del sistema con reglas anti-alucinación.
        query (str): Consulta actual del ciudadano (inmutable).
        tenant_id (str): Identificador de la sede de tránsito.
        summary (str): Resumen asíncrono de la conversación.
        turns (Sequence[ChatTurn]): Historial reciente de la ventana deslizante.
        chunks (Sequence[Chunk]): Fragmentos oficiales ordenados por relevancia.
        max_tokens (int): Techo objetivo de tokens (por defecto 3.800).

    Returns:
        tuple[tuple[ChatTurn, ...], str, int]: Tupla con los turnos conservados,
        el texto de fragmentos formateado y el total estimado de tokens final.

    Raises:
        ValueError: Si ``max_tokens`` es menor a 200.

    Example:
        >>> turns_out, ctx_out, total = apply_rag_token_budget(sys_p, q, t, s, turns, chunks, 3800)
    """
    if max_tokens < 200:
        raise ValueError("max_tokens debe ser de al menos 200.")

    # 1. Base inmutable: system prompt + consulta + tenant + resumen
    base_text = f"{system_prompt}\n{query}\n{tenant_id}\n{summary}"
    base_tokens = estimate_tokens(base_text)

    # Evaluar tokens con todos los elementos actuales
    current_turns = list(turns)
    current_chunks = list(chunks)

    def calc_total(t_list: list[ChatTurn], c_list: list[Chunk]) -> int:
        hist_text = "\n".join(f"{t.role}: {t.content}" for t in t_list)
        chunks_text = format_chunks_block(c_list)
        return base_tokens + estimate_tokens(hist_text) + estimate_tokens(chunks_text)

    total_tokens = calc_total(current_turns, current_chunks)
    if total_tokens <= max_tokens:
        return tuple(current_turns), format_chunks_block(current_chunks), total_tokens

    LOGGER.warning(
        "Presupuesto de tokens RAG excedido (%d > %d). Aplicando recorte priorizado.",
        total_tokens,
        max_tokens,
    )

    # 2. Recorte Nivel 1: Descartar turnos antiguos de la ventana deslizante
    while current_turns and calc_total(current_turns, current_chunks) > max_tokens:
        discarded_turn = current_turns.pop(0)  # Descartar el más antiguo
        LOGGER.info(
            "Recorte Nivel 1: Turno descartado de la ventana (rol: %s)",
            discarded_turn.role,
        )

    total_tokens = calc_total(current_turns, current_chunks)
    if total_tokens <= max_tokens:
        return tuple(current_turns), format_chunks_block(current_chunks), total_tokens

    # 3. Recorte Nivel 2: Descartar chunks de menor ranking (del último hacia el primero)
    while len(current_chunks) > 1 and calc_total(current_turns, current_chunks) > max_tokens:
        dropped_chunk = current_chunks.pop()  # Descartar el de menor ranking
        LOGGER.warning(
            "Recorte Nivel 2: Chunk descartado por presupuesto (id=%s, fuente=%s)",
            dropped_chunk.chunk_id,
            dropped_chunk.source,
        )

    # Si con 1 solo chunk aún excede el presupuesto, truncar ese chunk
    if current_chunks and calc_total(current_turns, current_chunks) > max_tokens:
        single_chunk = current_chunks[0]
        history_str = "\n".join(f"{t.role}: {t.content}" for t in current_turns)
        overhead = base_tokens + estimate_tokens(history_str)
        available_chars = max(100, int((max_tokens - overhead - 50) * 3.2))
        truncated_content = (
            single_chunk.content[:available_chars]
            + "\n[... Contenido truncado por límite de presupuesto de contexto ...]"
        )
        current_chunks = [
            Chunk(
                chunk_id=single_chunk.chunk_id,
                tenant_id=single_chunk.tenant_id,
                content=truncated_content,
                source=single_chunk.source,
                chunk_type=single_chunk.chunk_type,
                similarity=single_chunk.similarity,
                rrf_score=single_chunk.rrf_score,
                lexical_score=single_chunk.lexical_score,
                metadata=single_chunk.metadata,
            )
        ]

    final_chunks_str = format_chunks_block(current_chunks)
    final_total = calc_total(current_turns, current_chunks)
    return tuple(current_turns), final_chunks_str, final_total
