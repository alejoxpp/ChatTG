"""Pruebas unitarias para aislamiento territorial (F-04) y enfoque en tarifas."""

import uuid

import pytest

from app.application.services.chat_orchestrator import ChatOrchestratorService
from app.domain.entities.chat import Chunk, SessionMemory
from app.domain.schemas.chat import AnswerContext, ChatRequest, QueryClassification
from app.domain.services.jurisdiction_guard import detect_external_jurisdictions
from app.infrastructure.ai import langchain_rag
from app.infrastructure.ai.noop_reranker import NoOpReranker
from app.infrastructure.security.regex_pii_sanitizer import RegexPIISanitizer


def test_detect_external_jurisdictions_casos_f04() -> None:
    """Detecta jurisdicciones externas excluyendo el tenant activo."""
    assert detect_external_jurisdictions(
        "¿Cuánto cuesta el traspaso de un automóvil en Cundinamarca o en Bucaramanga?",
        tenant_id="giron",
    ) == ["Bucaramanga", "Cundinamarca"]

    assert (
        detect_external_jurisdictions(
            "¿Cuánto cuesta el traspaso de un automóvil en Girón?",
            tenant_id="giron",
        )
        == []
    )

    assert detect_external_jurisdictions(
        "¿Cuánto vale el traspaso en Floridablanca o Piedecuesta?",
        tenant_id="giron",
    ) == ["Floridablanca", "Piedecuesta"]


class _FixedClassifier:
    def __init__(self, classification: QueryClassification) -> None:
        self._classification = classification

    async def classify(
        self, query: str, memory: SessionMemory
    ) -> QueryClassification:
        return self._classification


class _RetrieverSpy:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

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
        self.calls.append(
            {
                "tenant_id": tenant_id,
                "query": query,
                "tramite": tramite,
                "limit": limit,
                "include_tariffs": include_tariffs,
            }
        )
        return [
            Chunk(
                chunk_id=1,
                tenant_id="nacional",
                content="Artículo 5.3.2.1. Requisitos nacionales de traspaso.",
                source="Resolución 20233040017145 de 2023",
                chunk_type="texto_legal",
                similarity=0.88,
            )
        ]


class _GeneratorSpy:
    def __init__(self, reply: str) -> None:
        self.calls: list[AnswerContext] = []
        self._reply = reply

    async def generate(self, context: AnswerContext) -> str:
        self.calls.append(context)
        return self._reply


class _NoopMemory:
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
async def test_f04_tarifa_otra_jurisdiccion_cortocircuita_en_fallback() -> None:
    """Caso F-04: tarifa en Cundinamarca/Bucaramanga -> fallback, sources=[], sin RAG."""
    session_id = uuid.uuid4()
    classification = QueryClassification(
        in_domain=True,
        prompt_injection=False,
        needs_clarification=False,
        tramite="traspaso",
        asks_for_price=True,
        asks_for_requirements=False,
        tipo_vehiculo="AUTO",
        external_jurisdictions=["Cundinamarca", "Bucaramanga"],
        rewritten_query="tarifa traspaso automovil Cundinamarca Bucaramanga",
    )
    retriever = _RetrieverSpy()
    generator = _GeneratorSpy("No debe ejecutarse.")

    service = ChatOrchestratorService(
        sanitizer=RegexPIISanitizer(),
        classifier=_FixedClassifier(classification),
        retriever=retriever,
        reranker=NoOpReranker(),
        generator=generator,
        memory=_NoopMemory(),
        min_similarity=0.20,
        retrieval_limit=6,
    )
    response = await service.execute(
        ChatRequest(
            tenant_id="giron",
            session_id=session_id,
            channel="web_widget",
            message="¿Cuánto cuesta el traspaso de un automóvil en Cundinamarca o en Bucaramanga?",
        )
    )

    assert response.status == "fallback"
    assert response.sources == []
    assert "Girón" in response.answer
    assert "$283.004" not in response.answer
    assert len(retriever.calls) == 0
    assert len(generator.calls) == 0


@pytest.mark.asyncio
async def test_mixto_requisitos_y_tarifa_otra_ciudad_excluye_tarifario_local() -> None:
    """Si pide requisitos y precio en Bucaramanga, llama retrieve(include_tariffs=False)."""
    session_id = uuid.uuid4()
    classification = QueryClassification(
        in_domain=True,
        prompt_injection=False,
        needs_clarification=False,
        tramite="traspaso",
        asks_for_price=True,
        asks_for_requirements=True,
        tipo_vehiculo="AUTO",
        external_jurisdictions=["Bucaramanga"],
        rewritten_query="requisitos y tarifa traspaso Bucaramanga",
    )
    retriever = _RetrieverSpy()
    generator = _GeneratorSpy(
        "Los requisitos nacionales están en el Artículo 5.3.2.1 de la Resolución "
        "20233040017145 de 2023; no cuento con tarifas locales de Bucaramanga."
    )

    service = ChatOrchestratorService(
        sanitizer=RegexPIISanitizer(),
        classifier=_FixedClassifier(classification),
        retriever=retriever,
        reranker=NoOpReranker(),
        generator=generator,
        memory=_NoopMemory(),
        min_similarity=0.20,
        retrieval_limit=6,
    )
    response = await service.execute(
        ChatRequest(
            tenant_id="giron",
            session_id=session_id,
            channel="web_widget",
            message="¿Qué requisitos necesito y cuánto cuesta un traspaso en Bucaramanga?",
        )
    )

    assert response.status == "ok"
    assert len(retriever.calls) == 1
    assert retriever.calls[0]["include_tariffs"] is False
    assert len(generator.calls) == 1


def test_rag_prompt_reglas_ciudad_solo_tarifa_y_atribucion() -> None:
    """Verifica reglas compactas de equivalencias, veracidad y atribución de fuentes."""
    prompt = langchain_rag._RAG_SYSTEM_TEMPLATE
    assert "AUTO=carro/automóvil/camioneta" in prompt
    assert "Tarifario Oficial solo si entregas precios" in prompt
    assert "Resolución 20233040017145 de 2023" in prompt
