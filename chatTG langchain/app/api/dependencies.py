"""Contenedor de Inyección de Dependencias (DIP) para FastAPI.

Resuelve los adaptadores concretos que implementan los puertos del dominio,
permitiendo cambiar proveedores (Open/Closed) sin modificar el orquestador.
"""

from functools import lru_cache
from typing import Annotated, cast

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncEngine

from app.application.services.chat_orchestrator import ChatOrchestratorService
from app.core.config import Settings, get_settings
from app.domain.ports.llm_ports import (
    AnswerGeneratorPort,
    MemorySummarizerPort,
    QueryClassifierPort,
)
from app.domain.ports.memory_port import SessionMemoryPort
from app.domain.ports.pii_sanitizer import PIISanitizerPort
from app.domain.ports.retriever_port import QueryEmbeddingPort, RerankerPort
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


@lru_cache(maxsize=1)
def get_pii_sanitizer() -> PIISanitizerPort:
    """Resuelve el sanitizador PII basado en expresiones regulares (Ley 1581)."""
    return RegexPIISanitizer()


@lru_cache(maxsize=1)
def _cached_embedding_provider(factory_path: str) -> QueryEmbeddingPort:
    return create_embedding_provider(factory_path)


def get_embedding_provider(
    settings: Annotated[Settings, Depends(get_settings)],
) -> QueryEmbeddingPort:
    """Resuelve y reutiliza el proveedor de embeddings configurado."""
    return _cached_embedding_provider(settings.embedding_factory)


@lru_cache(maxsize=1)
def _cached_query_classifier(
    fast_model: str, llm_factory: str
) -> QueryClassifierPort:
    return LangChainQueryClassifier(get_settings())


def get_query_classifier(
    settings: Annotated[Settings, Depends(get_settings)],
) -> QueryClassifierPort:
    """Resuelve y reutiliza el clasificador rápido."""
    return _cached_query_classifier(settings.fast_model, settings.llm_factory)


@lru_cache(maxsize=1)
def _cached_answer_generator(
    rag_model: str, llm_factory: str, max_tokens: int
) -> AnswerGeneratorPort:
    return LangChainAnswerGenerator(get_settings())


def get_answer_generator(
    settings: Annotated[Settings, Depends(get_settings)],
) -> AnswerGeneratorPort:
    """Resuelve y reutiliza el generador RAG."""
    return _cached_answer_generator(
        settings.rag_model, settings.llm_factory, settings.max_rag_input_tokens
    )


@lru_cache(maxsize=1)
def get_reranker() -> RerankerPort:
    """Resuelve el reranker pasante para Fase 1."""
    return NoOpReranker()


def get_session_memory(
    request: Request, settings: Annotated[Settings, Depends(get_settings)]
) -> SessionMemoryPort:
    """Resuelve el adaptador de memoria con parámetros de retención."""
    return PostgresSessionMemory(
        get_engine(request), settings.memory_window, settings.session_ttl_days
    )


@lru_cache(maxsize=1)
def _cached_memory_summarizer(
    fast_model: str, llm_factory: str
) -> MemorySummarizerPort:
    return LangChainMemorySummarizer(get_settings())


def get_memory_summarizer(
    settings: Annotated[Settings, Depends(get_settings)],
) -> MemorySummarizerPort:
    """Resuelve y reutiliza el resumen asíncrono basado en FAST_MODEL."""
    return _cached_memory_summarizer(settings.fast_model, settings.llm_factory)


def get_chat_orchestrator(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    sanitizer: Annotated[PIISanitizerPort, Depends(get_pii_sanitizer)],
    classifier: Annotated[QueryClassifierPort, Depends(get_query_classifier)],
    embedding: Annotated[QueryEmbeddingPort, Depends(get_embedding_provider)],
    reranker: Annotated[RerankerPort, Depends(get_reranker)],
    generator: Annotated[AnswerGeneratorPort, Depends(get_answer_generator)],
) -> ChatOrchestratorService:
    """Inyecta puertos concretos en el caso de uso de chat.

    Dependencias resueltas por contrato (DIP): la orquestación depende solo de
    abstracciones, y aquí se conectan a implementaciones concretas.
    """
    memory = get_session_memory(request, settings)
    retriever = PgVectorHybridRetriever(
        get_engine(request),
        embedding,
        settings.min_similarity,
        settings.min_lexical_score,
        settings.tramite_boost_weight,
    )
    return ChatOrchestratorService(
        sanitizer=sanitizer,
        classifier=classifier,
        retriever=retriever,
        reranker=reranker,
        generator=generator,
        memory=memory,
        min_similarity=settings.min_similarity,
        retrieval_limit=settings.retrieval_limit,
    )
