"""Pruebas unitarias para aclaración M-01/T-04 y limpieza de placeholders."""

import uuid

import pytest

from app.application.services.chat_orchestrator import ChatOrchestratorService
from app.domain.entities.chat import ChatTurn, Chunk, SessionMemory
from app.domain.schemas.chat import AnswerContext, ChatRequest, QueryClassification
from app.infrastructure.ai import langchain_rag
from app.infrastructure.ai.noop_reranker import NoOpReranker
from app.infrastructure.ai.output_formatter import clean_chat_output
from app.infrastructure.security.regex_pii_sanitizer import RegexPIISanitizer


def test_rag_prompt_sin_placeholders_y_con_reglas_negacion_y_casos_especiales() -> None:
    """El system prompt no tiene placeholders y prohíbe invertir negaciones."""
    prompt = langchain_rag._RAG_SYSTEM_TEMPLATE
    assert "[Respuesta directa" not in prompt
    assert "[Incluir" not in prompt
    assert "[Artículo" not in prompt
    assert "no se requerirá" in prompt
    assert "exento" in prompt
    assert "[SIN_EVIDENCIA]" in prompt


def test_clean_chat_output_remueve_placeholders_filtrados_y_conserva_pii() -> None:
    """Remueve corchetes de plantilla sin alterar precios ni marcadores PII."""
    raw = (
        "Con gusto le aclaro. [Respuesta directa a la pregunta del ciudadano]. "
        "El valor para [CEDULA_OCULTA] es $178.521 COP."
    )
    cleaned = clean_chat_output(raw)
    assert "[Respuesta directa" not in cleaned
    assert "[CEDULA_OCULTA]" in cleaned
    assert "$178.521 COP" in cleaned


class _SequenceClassifier:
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
                chunk_id=10,
                tenant_id="nacional",
                content="Artículo 5.3.2.1. Requisitos de traspaso ordinario.",
                source="Resolución 20233040017145 de 2023",
                chunk_type="texto_legal",
                similarity=0.9,
            ),
            Chunk(
                chunk_id=11,
                tenant_id="giron",
                content="Traspaso MOTO: $178.521 COP.",
                source="Tarifario Oficial de Tránsito de Girón",
                chunk_type="tabla_tarifa",
                similarity=0.88,
            ),
        ]


class _GeneratorSpy:
    def __init__(self, reply: str) -> None:
        self.calls: list[AnswerContext] = []
        self._reply = reply

    async def generate(self, context: AnswerContext) -> str:
        self.calls.append(context)
        return self._reply


class _MemoryRecorder:
    def __init__(self, initial: SessionMemory) -> None:
        self._memory = initial
        self.saved_slots: list[dict[str, str | None]] = []

    async def load(self, session_id: str, tenant_id: str) -> SessionMemory:
        return self._memory

    async def save_turns(
        self, session_id: str, tenant_id: str, user_text: str, assistant_text: str
    ) -> None:
        return None

    async def update_slots(
        self, session_id: str, tenant_id: str, slots: dict[str, str | None]
    ) -> None:
        self.saved_slots.append(dict(slots))


@pytest.mark.asyncio
async def test_m01_turno_1_solo_precio_sin_vehiculo_cortocircuita_rag() -> None:
    """M-01 Turno 1: retorna needs_clarification, guarda tramite y NO llama RAG."""
    session_id = uuid.uuid4()
    classification = QueryClassification(
        in_domain=True,
        prompt_injection=False,
        needs_clarification=True,
        tramite="traspaso",
        asks_for_price=True,
        asks_for_requirements=False,
        tipo_vehiculo=None,
        rewritten_query="tarifa traspaso Girón",
    )
    retriever = _RetrieverSpy()
    generator = _GeneratorSpy("No debería ejecutarse.")
    memory = _MemoryRecorder(SessionMemory(session_id=str(session_id), tenant_id="giron"))

    service = ChatOrchestratorService(
        sanitizer=RegexPIISanitizer(),
        classifier=_SequenceClassifier(classification),
        retriever=retriever,
        reranker=NoOpReranker(),
        generator=generator,
        memory=memory,
        min_similarity=0.20,
        retrieval_limit=6,
    )
    response = await service.execute(
        ChatRequest(
            tenant_id="giron",
            session_id=session_id,
            channel="web_widget",
            message="¿Cuánto cuesta un traspaso en Girón?",
        )
    )

    assert response.status == "needs_clarification"
    assert response.sources == []
    assert len(generator.calls) == 0
    assert len(retriever.calls) == 0
    assert memory.saved_slots[-1]["tramite"] == "traspaso"


@pytest.mark.asyncio
async def test_m01_turno_2_moto_recupera_tarifa_y_responde_ok() -> None:
    """M-01 Turno 2: con tramite previo y tipo_vehiculo='MOTO', responde ok."""
    session_id = uuid.uuid4()
    prev_memory = SessionMemory(
        session_id=str(session_id),
        tenant_id="giron",
        turns=[ChatTurn(role="user", content="¿Cuánto cuesta un traspaso en Girón?")],
        extracted_slots={"tramite": "traspaso"},
    )
    classification = QueryClassification(
        in_domain=True,
        prompt_injection=False,
        needs_clarification=False,
        tramite=None,
        asks_for_price=False,
        asks_for_requirements=False,
        tipo_vehiculo="MOTO",
        rewritten_query="moto",
        topic_changed=False,
    )
    retriever = _RetrieverSpy()
    generator = _GeneratorSpy("El traspaso de motocicleta cuesta $178.521 COP.")
    memory = _MemoryRecorder(prev_memory)

    service = ChatOrchestratorService(
        sanitizer=RegexPIISanitizer(),
        classifier=_SequenceClassifier(classification),
        retriever=retriever,
        reranker=NoOpReranker(),
        generator=generator,
        memory=memory,
        min_similarity=0.20,
        retrieval_limit=6,
    )
    response = await service.execute(
        ChatRequest(
            tenant_id="giron",
            session_id=session_id,
            channel="web_widget",
            message="Es una moto",
        )
    )

    assert response.status == "ok"
    assert len(retriever.calls) == 1
    assert retriever.calls[0]["tramite"] == "traspaso"
    assert retriever.calls[0]["include_tariffs"] is True
    assert len(generator.calls) == 1


@pytest.mark.asyncio
async def test_t04_requisitos_y_precio_sin_vehiculo_genera_y_pide_aclaracion() -> None:
    """T-04: pregunta requisitos y precio sin vehículo -> genera y pide clase."""
    session_id = uuid.uuid4()
    classification = QueryClassification(
        in_domain=True,
        prompt_injection=False,
        needs_clarification=True,
        tramite="traspaso",
        asks_for_price=True,
        asks_for_requirements=True,
        tipo_vehiculo=None,
        rewritten_query="requisitos y costo traspaso vehículo",
    )
    retriever = _RetrieverSpy()
    generator = _GeneratorSpy(
        "Necesita FUN, contrato, RUNT y SOAT. ¿Para qué clase de vehículo?"
    )
    memory = _MemoryRecorder(SessionMemory(session_id=str(session_id), tenant_id="giron"))

    service = ChatOrchestratorService(
        sanitizer=RegexPIISanitizer(),
        classifier=_SequenceClassifier(classification),
        retriever=retriever,
        reranker=NoOpReranker(),
        generator=generator,
        memory=memory,
        min_similarity=0.20,
        retrieval_limit=6,
    )
    response = await service.execute(
        ChatRequest(
            tenant_id="giron",
            session_id=session_id,
            channel="web_widget",
            message="¿Qué necesito y cuánto cuesta un traspaso?",
        )
    )

    assert response.status == "needs_clarification"
    assert len(generator.calls) == 1
    assert len(retriever.calls) == 1
    assert retriever.calls[0]["include_tariffs"] is True
