"""Pruebas unitarias para soft boost, sincronización de fallback y async summary."""

import uuid
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import BackgroundTasks

from app.api.v1.endpoints.chat import post_chat_message
from app.application.services.chat_orchestrator import ChatOrchestratorService
from app.core.config import Settings
from app.domain.entities.chat import Chunk, SessionMemory
from app.domain.schemas.chat import (
    AnswerContext,
    ChatRequest,
    ChatResponse,
    QueryClassification,
)
from app.infrastructure.ai.noop_reranker import NoOpReranker
from app.infrastructure.ai.output_formatter import extract_fallback_signal
from app.infrastructure.database.pgvector_retriever import HYBRID_SEARCH_SQL
from app.infrastructure.security.regex_pii_sanitizer import RegexPIISanitizer


def test_hybrid_search_sql_usa_soft_boost_sin_order_booleano() -> None:
    """Verifica final_score con :tramite_boost, :include_tariffs y multitenant."""
    sql_text = str(HYBRID_SEARCH_SQL)
    assert "AS final_score" in sql_text
    assert ":tramite_boost" in sql_text
    assert "ORDER BY final_score DESC, s.similarity DESC" in sql_text
    assert ":include_tariffs" in sql_text
    assert "tenant_id IN ('nacional', :tenant_id)" in sql_text
    assert "vigencia_activa = true" in sql_text


def test_regresion_h04_soft_boost_no_expulsa_articulo_correcto() -> None:
    """Caso H-04: Art. 5.1.12 (0.032) vence a cancelacion_matricula (0.016+0.005)."""
    tramite_clasificado = "cancelacion_matricula"
    tramite_boost = 0.005

    candidatos = [
        {"articulo": "5.3.5.1", "tramite": "cancelacion_matricula", "rrf_score": 0.016},
        {"articulo": "5.1.12", "tramite": "general_runt", "rrf_score": 0.032},
    ]
    ordenados = sorted(
        candidatos,
        key=lambda c: c["rrf_score"]
        + (tramite_boost if c["tramite"] == tramite_clasificado else 0.0),
        reverse=True,
    )
    assert ordenados[0]["articulo"] == "5.1.12"


def test_extract_fallback_signal_detecta_y_limpia_sin_evidencia() -> None:
    """Limpia [SIN_EVIDENCIA] y detecta aperturas claras de no-evidencia."""
    cleaned_1, is_fb_1 = extract_fallback_signal(
        "[SIN_EVIDENCIA] No encontré información oficial sobre esa consulta."
    )
    assert is_fb_1 is True
    assert "[SIN_EVIDENCIA]" not in cleaned_1
    assert cleaned_1.startswith("No encontré información oficial")

    cleaned_2, is_fb_2 = extract_fallback_signal(
        "Lo siento, pero no encontré información oficial en la base de datos."
    )
    assert is_fb_2 is True
    assert "no encontré información oficial" in cleaned_2.lower()

    cleaned_3, is_fb_3 = extract_fallback_signal(
        "Con gusto le explico. El traspaso cuesta $283.004 COP."
    )
    assert is_fb_3 is False
    assert "$283.004 COP" in cleaned_3


class _StubClassifier:
    async def classify(
        self, query: str, memory: SessionMemory
    ) -> QueryClassification:
        return QueryClassification(
            in_domain=True,
            prompt_injection=False,
            needs_clarification=False,
            tramite="general_runt",
            rewritten_query="errores de digitacion correccion RUNT",
            topic_changed=False,
            asks_for_price=False,
        )


class _StubRetriever:
    async def retrieve(
        self,
        tenant_id: str,
        query: str,
        tramite: str | None,
        limit: int,
        include_tariffs: bool = True,
        prioritize_tariffs: bool = False,
        vehicle_class: str | None = None,
    ) -> list[Chunk]:
        return [
            Chunk(
                chunk_id=i,
                tenant_id="nacional",
                content=f"Fragmento {i} no relacionado.",
                source="Resolución 20233040017145 de 2023",
                chunk_type="texto_legal",
                similarity=0.65,
            )
            for i in range(1, 7)
        ]


class _FallbackGenerator:
    async def generate(self, context: AnswerContext) -> str:
        return (
            "[SIN_EVIDENCIA] No encontré información oficial cargada sobre "
            "esa consulta en mi base."
        )


class _StubMemory:
    async def load(self, session_id: str, tenant_id: str) -> SessionMemory:
        return SessionMemory(session_id=session_id, tenant_id=tenant_id)

    async def save_turns(
        self, session_id: str, tenant_id: str, user_text: str, assistant_text: str
    ) -> None:
        return None

    async def update_slots(
        self, session_id: str, tenant_id: str, slots: dict[str, str | None]
    ) -> None:
        return None


@pytest.mark.asyncio
async def test_orchestrator_sincroniza_fallback_y_sources_vacios() -> None:
    """Si RAG_MODEL emite [SIN_EVIDENCIA], responde status='fallback' y sources=[]."""
    service = ChatOrchestratorService(
        sanitizer=RegexPIISanitizer(),
        classifier=_StubClassifier(),
        retriever=_StubRetriever(),
        reranker=NoOpReranker(),
        generator=_FallbackGenerator(),
        memory=_StubMemory(),
        min_similarity=0.20,
        retrieval_limit=6,
    )
    request = ChatRequest(
        tenant_id="giron",
        session_id=uuid.uuid4(),
        channel="web_widget",
        message="Consulta sin respaldo en los fragmentos recuperados",
    )
    response = await service.execute(request)

    assert response.status == "fallback"
    assert response.sources == []
    assert "[SIN_EVIDENCIA]" not in response.answer
    assert "No cuento con información oficial suficiente" in response.answer


@pytest.mark.asyncio
async def test_enable_async_summary_false_no_encola_tarea() -> None:
    """Cuando enable_async_summary=False, no agrega refresh_session_summary."""
    session_id = uuid.uuid4()
    orchestrator = Mock()
    orchestrator.execute = AsyncMock(
        return_value=ChatResponse(
            session_id=session_id,
            status="ok",
            answer="Respuesta de prueba.",
            sources=[],
        )
    )
    bg_tasks = BackgroundTasks()
    request = ChatRequest(
        tenant_id="giron",
        session_id=session_id,
        channel="web_widget",
        message="Hola",
    )

    await post_chat_message(
        request=request,
        background_tasks=bg_tasks,
        orchestrator=orchestrator,
        memory=Mock(),
        summarizer=Mock(),
        settings=Settings(enable_async_summary=False),
    )
    assert len(bg_tasks.tasks) == 0
