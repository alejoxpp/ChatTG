"""Contenedor de Inyección de Dependencias (DIP) para FastAPI.

Resuelve los adaptadores concretos que implementan los puertos del dominio,
permitiendo cambiar proveedores (Open/Closed) sin modificar el orquestador.
"""

from functools import lru_cache
from typing import Annotated, cast

from fastapi import Depends, Header, Request
from sqlalchemy.ext.asyncio import AsyncEngine

from app.application.services.aviso_service import AvisoService
from app.application.services.calendar_service import CalendarService
from app.application.services.canal_service import CanalService
from app.application.services.chat_orchestrator import ChatOrchestratorService
from app.application.services.chunk_service import ChunkService
from app.application.services.pico_placa_service import PicoPlacaService
from app.application.services.sede_service import SedeService
from app.application.services.tariff_service import TariffService
from app.core.config import Settings, get_settings
from app.domain.entities.admin import AdminSession
from app.domain.ports.audit_port import AuditPort
from app.domain.ports.aviso_port import AvisoPort
from app.domain.ports.calendar_port import CalendarPort
from app.domain.ports.canal_port import CanalPort
from app.domain.ports.chunk_port import ChunkPort
from app.domain.ports.knowledge_sync_port import KnowledgeSyncPort
from app.domain.ports.llm_ports import (
    AnswerGeneratorPort,
    MemorySummarizerPort,
    QueryClassifierPort,
)
from app.domain.ports.memory_port import SessionMemoryPort
from app.domain.ports.pico_placa_port import PicoPlacaPort
from app.domain.ports.pii_sanitizer import PIISanitizerPort
from app.domain.ports.retriever_port import QueryEmbeddingPort, RerankerPort
from app.domain.ports.sede_port import SedePort
from app.domain.ports.tariff_port import TariffPort
from app.infrastructure.ai.langchain_classifier import LangChainQueryClassifier
from app.infrastructure.ai.langchain_factory import create_embedding_provider
from app.infrastructure.ai.langchain_rag import LangChainAnswerGenerator
from app.infrastructure.ai.langchain_summarizer import LangChainMemorySummarizer
from app.infrastructure.ai.noop_reranker import NoOpReranker
from app.infrastructure.database.audit_repository import AuditRepositoryAdapter
from app.infrastructure.database.aviso_repository import AvisoRepositoryAdapter
from app.infrastructure.database.calendar_repository import CalendarRepositoryAdapter
from app.infrastructure.database.canal_repository import CanalRepositoryAdapter
from app.infrastructure.database.chunk_repository import ChunkRepositoryAdapter
from app.infrastructure.database.knowledge_sync_repository import (
    KnowledgeSyncRepositoryAdapter,
)
from app.infrastructure.database.pgvector_retriever import PgVectorHybridRetriever
from app.infrastructure.database.pico_placa_repository import PicoPlacaRepositoryAdapter
from app.infrastructure.database.postgres_memory import PostgresSessionMemory
from app.infrastructure.database.sede_repository import SedeRepositoryAdapter
from app.infrastructure.database.tariff_repository import TariffRepositoryAdapter
from app.infrastructure.security.api_key_auth import ApiKeyAuthAdapter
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


def get_calendar_adapter() -> CalendarRepositoryAdapter:
    """Resuelve el adaptador de calendario de atención."""
    return CalendarRepositoryAdapter()


def get_pico_placa_adapter() -> PicoPlacaRepositoryAdapter:
    """Resuelve el adaptador de reglas de pico y placa."""
    return PicoPlacaRepositoryAdapter()


def get_chat_orchestrator(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    sanitizer: Annotated[PIISanitizerPort, Depends(get_pii_sanitizer)],
    classifier: Annotated[QueryClassifierPort, Depends(get_query_classifier)],
    embedding: Annotated[QueryEmbeddingPort, Depends(get_embedding_provider)],
    reranker: Annotated[RerankerPort, Depends(get_reranker)],
    generator: Annotated[AnswerGeneratorPort, Depends(get_answer_generator)],
    calendar: Annotated[CalendarPort, Depends(get_calendar_adapter)],
    pico_placa: Annotated[PicoPlacaPort, Depends(get_pico_placa_adapter)],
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
        calendar_port=calendar,
        pico_placa_port=pico_placa,
    )


def get_auth_adapter() -> ApiKeyAuthAdapter:
    """Resuelve el adaptador de autenticación por API key."""
    return ApiKeyAuthAdapter()


def get_audit_adapter() -> AuditRepositoryAdapter:
    """Resuelve el adaptador de auditoría."""
    return AuditRepositoryAdapter()


def get_knowledge_sync(
    embedding: Annotated[QueryEmbeddingPort, Depends(get_embedding_provider)],
) -> KnowledgeSyncPort:
    """Resuelve el sincronizador CRUD → base documental del chat."""
    return KnowledgeSyncRepositoryAdapter(embedding_provider=embedding)


def require_admin(
    auth: Annotated[ApiKeyAuthAdapter, Depends(get_auth_adapter)],
    x_admin_key: Annotated[str | None, Header(alias="X-Admin-Key")] = None,
) -> AdminSession:
    """Dependency que requiere autenticación y rol admin."""
    from fastapi import HTTPException

    if not x_admin_key:
        raise HTTPException(status_code=401, detail="API key requerida")

    session = auth.authenticate(x_admin_key)
    if not session:
        raise HTTPException(status_code=401, detail="API key inválida")

    if not auth.has_permission(session.user, "crear"):
        raise HTTPException(status_code=403, detail="Permiso de administrador requerido")

    return session


def require_editor_or_admin(
    auth: Annotated[ApiKeyAuthAdapter, Depends(get_auth_adapter)],
    x_admin_key: Annotated[str | None, Header(alias="X-Admin-Key")] = None,
) -> AdminSession:
    """Dependency que requiere rol editor o admin."""
    from fastapi import HTTPException

    if not x_admin_key:
        raise HTTPException(status_code=401, detail="API key requerida")

    session = auth.authenticate(x_admin_key)
    if not session:
        raise HTTPException(status_code=401, detail="API key inválida")

    if session.user.rol not in ("admin", "editor"):
        raise HTTPException(status_code=403, detail="Rol editor o administrador requerido")

    return session


def require_any_authenticated(
    auth: Annotated[ApiKeyAuthAdapter, Depends(get_auth_adapter)],
    x_admin_key: Annotated[str | None, Header(alias="X-Admin-Key")] = None,
) -> AdminSession:
    """Dependency que requiere cualquier rol autenticado (incluido solo_lectura)."""
    from fastapi import HTTPException

    if not x_admin_key:
        raise HTTPException(status_code=401, detail="API key requerida")

    session = auth.authenticate(x_admin_key)
    if not session:
        raise HTTPException(status_code=401, detail="API key inválida")

    return session


def get_calendar_service(
    calendar: Annotated[CalendarPort, Depends(get_calendar_adapter)],
    audit: Annotated[AuditPort, Depends(get_audit_adapter)],
) -> CalendarService:
    """Resuelve el servicio de calendario de atención."""
    return CalendarService(calendar_port=calendar, audit_port=audit)


def get_tariff_adapter() -> TariffRepositoryAdapter:
    """Resuelve el adaptador de tarifas."""
    return TariffRepositoryAdapter()


def get_tariff_service(
    tariff: Annotated[TariffPort, Depends(get_tariff_adapter)],
    audit: Annotated[AuditPort, Depends(get_audit_adapter)],
    knowledge: Annotated[KnowledgeSyncPort, Depends(get_knowledge_sync)],
) -> TariffService:
    """Resuelve el servicio de tarifas."""
    return TariffService(
        tariff_port=tariff, audit_port=audit, knowledge_port=knowledge
    )


def get_sede_adapter() -> SedeRepositoryAdapter:
    """Resuelve el adaptador de sedes."""
    return SedeRepositoryAdapter()


def get_sede_service(
    sede: Annotated[SedePort, Depends(get_sede_adapter)],
    audit: Annotated[AuditPort, Depends(get_audit_adapter)],
    knowledge: Annotated[KnowledgeSyncPort, Depends(get_knowledge_sync)],
) -> SedeService:
    """Resuelve el servicio de sedes."""
    return SedeService(sede_port=sede, audit_port=audit, knowledge_port=knowledge)


def get_canal_adapter() -> CanalRepositoryAdapter:
    """Resuelve el adaptador de canales."""
    return CanalRepositoryAdapter()


def get_canal_service(
    canal: Annotated[CanalPort, Depends(get_canal_adapter)],
    audit: Annotated[AuditPort, Depends(get_audit_adapter)],
    knowledge: Annotated[KnowledgeSyncPort, Depends(get_knowledge_sync)],
) -> CanalService:
    """Resuelve el servicio de canales."""
    return CanalService(canal_port=canal, audit_port=audit, knowledge_port=knowledge)


def get_aviso_adapter() -> AvisoRepositoryAdapter:
    """Resuelve el adaptador de avisos."""
    return AvisoRepositoryAdapter()


def get_aviso_service(
    aviso: Annotated[AvisoPort, Depends(get_aviso_adapter)],
    audit: Annotated[AuditPort, Depends(get_audit_adapter)],
    knowledge: Annotated[KnowledgeSyncPort, Depends(get_knowledge_sync)],
) -> AvisoService:
    """Resuelve el servicio de avisos."""
    return AvisoService(aviso_port=aviso, audit_port=audit, knowledge_port=knowledge)


def get_chunk_adapter() -> ChunkRepositoryAdapter:
    """Resuelve el adaptador de chunks."""
    return ChunkRepositoryAdapter()


def get_chunk_service(
    chunk: Annotated[ChunkPort, Depends(get_chunk_adapter)],
    audit: Annotated[AuditPort, Depends(get_audit_adapter)],
) -> ChunkService:
    """Resuelve el servicio de chunks."""
    return ChunkService(chunk_port=chunk, audit_port=audit)


def get_pico_placa_service(
    pico_placa: Annotated[PicoPlacaPort, Depends(get_pico_placa_adapter)],
    audit: Annotated[AuditPort, Depends(get_audit_adapter)],
    knowledge: Annotated[KnowledgeSyncPort, Depends(get_knowledge_sync)],
) -> PicoPlacaService:
    """Resuelve el servicio de pico y placa."""
    return PicoPlacaService(
        pico_placa_port=pico_placa, audit_port=audit, knowledge_port=knowledge
    )
