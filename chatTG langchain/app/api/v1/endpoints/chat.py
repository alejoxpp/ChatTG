"""Endpoint de conversación con persistencia y resumen en segundo plano."""

import logging
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends

from app.api.dependencies import get_chat_orchestrator, get_memory_summarizer, get_session_memory
from app.application.services.chat_orchestrator import ChatOrchestratorService
from app.core.config import Settings, get_settings
from app.domain.entities.chat import SessionMemory
from app.domain.ports.services import MemorySummarizerPort, SessionMemoryPort
from app.domain.schemas.chat import ChatRequest, ChatResponse

LOGGER = logging.getLogger(__name__)
router = APIRouter(prefix="/chat", tags=["chat"])


@router.post(
    "/messages",
    response_model=ChatResponse,
    status_code=200,
    summary="Atiende una consulta ciudadana sobre trámites de tránsito",
    responses={
        200: {
            "description": "Consulta procesada exitosamente con estado y fuentes oficiales.",
            "model": ChatResponse,
        },
        422: {
            "description": "Error de validación en los campos de entrada (Unprocessable Entity).",
            "content": {
                "application/json": {
                    "example": {
                        "detail": [{"loc": ["body", "message"], "msg": "Field required"}]
                    }
                }
            },
        },
        500: {
            "description": "Error interno o indisponibilidad de proveedores de infraestructura.",
            "content": {
                "application/json": {
                    "example": {"detail": "Error inesperado al procesar la consulta."}
                }
            },
        },
    },
)
async def post_chat_message(
    request: ChatRequest,
    background_tasks: BackgroundTasks,
    orchestrator: Annotated[ChatOrchestratorService, Depends(get_chat_orchestrator)],
    memory: Annotated[SessionMemoryPort, Depends(get_session_memory)],
    summarizer: Annotated[MemorySummarizerPort, Depends(get_memory_summarizer)],
    settings: Annotated[Settings | None, Depends(get_settings)] = None,
) -> ChatResponse:
    """Atiende una consulta ciudadana y programa la actualización de resumen en segundo plano.

    Orquesta la sanitización PII, clasificación estructurada, búsqueda híbrida en
    PostgreSQL/pgvector y generación fundamentada en normativa oficial.

    Args:
        request (ChatRequest): Mensaje ciudadano, sede ('giron'), canal e identificador
            de sesión (UUID).
        background_tasks (BackgroundTasks): Cola asíncrona para tareas posteriores
            a la respuesta HTTP.
        orchestrator (ChatOrchestratorService): Servicio de aplicación inyectado vía DIP.
        memory (SessionMemoryPort): Adaptador de memoria persistente en PostgreSQL.
        summarizer (MemorySummarizerPort): Adaptador de resumen asíncrono con FAST_MODEL.

    Returns:
        ChatResponse: Respuesta tipada con estado (``ok``, ``needs_clarification``,
        ``blocked``, ``fallback``), texto sanitizado y fuentes normativas.

    Raises:
        ValueError: Si los datos de la solicitud violan restricciones de dominio.
        RuntimeError: Si ocurre un fallo crítico no recuperable en infraestructura.

    HTTP Responses:
        200 OK: Respuesta estructurada entregada al ciudadano.
        422 Unprocessable Entity: Carga útil con campos ausentes o formato inválido.
        500 Internal Server Error: Error interno de base de datos o modelo LLM.

    Example:
        >>> # POST /api/v1/chat/messages
        >>> # {"tenant_id": "giron", "session_id": "...", "channel": "web", "message": "traspaso"}
    """
    response = await orchestrator.execute(request)
    active_settings = settings or get_settings()
    if active_settings.enable_async_summary and response.status != "blocked":
        background_tasks.add_task(
            refresh_session_summary,
            memory,
            summarizer,
            str(request.session_id),
            request.tenant_id,
        )
    return response


async def refresh_session_summary(
    memory_port: SessionMemoryPort,
    summarizer: MemorySummarizerPort,
    session_id: str,
    tenant_id: str,
) -> None:
    """Actualiza el resumen después de completar la respuesta HTTP."""
    try:
        memory: SessionMemory = await memory_port.load(session_id, tenant_id)
        summary = await summarizer.summarize(memory)
        await memory_port.update_summary(session_id, tenant_id, summary)
    except Exception as exc:
        LOGGER.warning(
            "Fallo no bloqueante al refrescar resumen de sesión: "
            "session_id=%s, tenant_id=%s, error_type=%s",
            session_id,
            tenant_id,
            type(exc).__name__,
        )
