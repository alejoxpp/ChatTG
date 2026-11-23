"""Contenedor de InyecciĂłn de Dependencias (DIP) para FastAPI.

Resuelve los adaptadores concretos que implementan los puertos del dominio,
permitiendo cambiar proveedores (Open/Closed) sin modificar el orquestador.
"""

from typing import Annotated, cast

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncEngine

from app.application.services.chat_orchestrator import ChatOrchestratorService
from app.core.config import Settings, get_settings
from app.domain.ports.llm_ports import MemorySummarizerPort
from app.domain.ports.memory_port import SessionMemoryPort
from app.domain.ports.pii_sanitizer import PIISanitizerPort
from app.infrastructure.ai.langchain_classifier import LangChainQueryClassifier
from app.infrastructure.ai.langchain_factory import create_embedding_provider
from app.infrastructure.ai.langchain_rag import LangChainAnswerGenerator
from app.infrastructure.ai.langchain_summarizer import LangChainMemorySummarizer
from app.infrastructure.ai.noop_reranker import NoOpReranker
from app.infrastructure.database.pgvector_retriever import PgVectorHybridRetriever
from app.infrastructure.database.postgres_memory import PostgresSessionMemory
from app.infrastructure.security.regex_pii_sanitizer import RegexPIISanitizer


def get_engine(request: Request) -> AsyncEngine:
    """Obtiene el engine creado durante el lifespan de FastAPI."""
    return cast(AsyncEngine, request.app.state.engine)


def get_pii_sanitizer() -> PIISanitizerPort:
    """Resuelve el sanitizador PII basado en expresiones regulares (Ley 1581)."""
    return RegexPIISanitizer()


def get_session_memory(
    request: Request, settings: Annotated[Settings, Depends(get_settings)]
) -> SessionMemoryPort:
    """Resuelve el adaptador de memoria con parámetros de retención."""
    return PostgresSessionMemory(
        get_engine(request), settings.memory_window, settings.session_ttl_days
    )


def get_memory_summarizer(
    settings: Annotated[Settings, Depends(get_settings)],
) -> MemorySummarizerPort:
    """Resuelve el resumen asíncrono basado en FAST_MODEL."""
    return LangChainMemorySummarizer(settings)


def get_chat_orchestrator(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    sanitizer: Annotated[PIISanitizerPort, Depends(get_pii_sanitizer)],
) -> ChatOrchestratorService:
    """Inyecta puertos concretos en el caso de uso de chat.

    Dependencias resueltas por contrato (DIP): la orquestación depende solo de
    abstracciones, y aquí se conectan a implementaciones concretas.
    """
    memory = get_session_memory(request, settings)
    embedding = create_embedding_provider(settings.embedding_factory)
    retriever = PgVectorHybridRetriever(
        get_engine(request),
        embedding,
        settings.min_similarity,
        settings.min_lexical_score,
    )
    return ChatOrchestratorService(
        sanitizer=sanitizer,
        classifier=LangChainQueryClassifier(settings),
        retriever=retriever,
        reranker=NoOpReranker(),
        generator=LangChainAnswerGenerator(settings),
        memory=memory,
        min_similarity=settings.min_similarity,
        retrieval_limit=settings.retrieval_limit,
    )