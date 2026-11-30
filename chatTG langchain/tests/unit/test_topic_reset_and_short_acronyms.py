"""Pruebas unitarias para reseteo por cambio de tema y siglas cortas (H-03)."""

import uuid

import pytest

from app.application.services.chat_orchestrator import ChatOrchestratorService
from app.domain.entities.chat import ChatTurn, Chunk, SessionMemory
from app.domain.schemas.chat import AnswerContext, ChatRequest, QueryClassification
from app.infrastructure.ai.noop_reranker import NoOpReranker
from app.infrastructure.database.pgvector_retriever import (
    HYBRID_SEARCH_SQL,
    build_spanish_or_tsquery,
)
from app.infrastructure.security.regex_pii_sanitizer import RegexPIISanitizer


def test_build_spanish_or_tsquery_caso_h03_conserva_siglas_cortas() -> None:
    """Caso H-03: conserva ventanilla, virtual, qr, improntas y pse."""
    query = (
        "Si hago el trámite por ventanilla virtual, ¿puedo mandar foto "
        "del código QR en vez de improntas físicas y pagar por PSE?"
    )
    ts_query = build_spanish_or_tsquery(query)
    terms = ts_query.split(" | ")

    for expected in ("ventanilla", "virtual", "qr", "improntas", "pse"):
        assert expected in terms


def test_query_classification_defaults_h03() -> None:
    """Verifica que topic_changed y asks_for_price existan con default False."""
    classification = QueryClassification(
        in_domain=True,
        prompt_injection=False,
        needs_clarification=False,
    )
    assert classification.topic_changed is False
    assert classification.asks_for_price is False


def test_hybrid_search_sql_filtra_tarifas_y_mantiene_multitenant() -> None:
    """Verifica :include_tariffs y aislamiento tenant_id/vigencia_activa."""
    sql_text = str(HYBRID_SEARCH_SQL)
    assert ":include_tariffs" in sql_text
    assert "tipo_chunk <> 'tabla_tarifa'" in sql_text
    assert "tenant_id IN ('nacional', :tenant_id)" in sql_text
    assert "vigencia_activa = true" in sql_text


class _CapturingRetriever:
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
                chunk_id=501,
                tenant_id="nacional",
                content="Artículo 5.1.16. Ventanilla virtual y pagos PSE.",
                source="Resolución 20233040017145 de 2023",
                chunk_type="texto_legal",
                similarity=0.89,
            )
        ]


class _CapturingGenerator:
    def __init__(self) -> None:
        self.contexts: list[AnswerContext] = []

    async def generate(self, context: AnswerContext) -> str:
        self.contexts.append(context)
        return "Puede presentar código QR y pagar por PSE."


class _FixedClassifier:
    def __init__(self, classification: QueryClassification) -> None:
        self._classification = classification

    async def classify(
        self, query: str, memory: SessionMemory
    ) -> QueryClassification:
        return self._classification


class _MemorySpy:
    def __init__(self, memory: SessionMemory) -> None:
        self._memory = memory
        self.updated_slots: list[dict[str, str | None]] = []

    async def load(self, session_id: str, tenant_id: str) -> SessionMemory:
        return self._memory

    async def save_turns(
        self, session_id: str, tenant_id: str, user_text: str, assistant_text: str
    ) -> None:
        return None

    async def update_slots(
        self, session_id: str, tenant_id: str, slots: dict[str, str | None]
    ) -> None:
        self.updated_slots.append(dict(slots))


@pytest.mark.asyncio
async def test_topic_changed_resetea_historial_slots_y_omite_tarifas() -> None:
    """Si topic_changed=True y asks_for_price=False, limpia contexto previo."""
    session_uuid = uuid.uuid4()
    old_memory = SessionMemory(
        session_id=str(session_uuid),
        tenant_id="giron",
        turns=[
            ChatTurn(role="user", content="¿Cómo aplico Ley 488 a un remolque?"),
            ChatTurn(role="assistant", content="Remolque exento de impuesto."),
        ],
        extracted_slots={"tipo_vehiculo": "remolque", "tramite": "matricula"},
        summary="Consulta previa sobre matrícula de remolque.",
    )
    classification = QueryClassification(
        in_domain=True,
        prompt_injection=False,
        needs_clarification=False,
        tramite="general_runt",
        slots={"modalidad": "ventanilla_virtual"},
        rewritten_query="ventanilla virtual foto código QR improntas pago PSE",
        topic_changed=True,
        asks_for_price=False,
    )
    retriever = _CapturingRetriever()
    generator = _CapturingGenerator()
    memory_spy = _MemorySpy(old_memory)

    service = ChatOrchestratorService(
        sanitizer=RegexPIISanitizer(),
        classifier=_FixedClassifier(classification),
        retriever=retriever,
        reranker=NoOpReranker(),
        generator=generator,
        memory=memory_spy,
        min_similarity=0.20,
        retrieval_limit=6,
    )

    request = ChatRequest(
        tenant_id="giron",
        session_id=session_uuid,
        channel="web_widget",
        message=(
            "Si hago el trámite por ventanilla virtual, ¿puedo mandar foto "
            "del código QR en vez de improntas físicas y pagar por PSE?"
        ),
    )
    response = await service.execute(request)

    assert response.status == "ok"
    assert len(retriever.calls) == 1
    assert retriever.calls[0]["include_tariffs"] is False
    assert "remolque" not in str(retriever.calls[0]["query"]).lower()

    assert len(generator.contexts) == 1
    ctx = generator.contexts[0]
    assert not ctx.turns
    assert ctx.summary == ""
    assert "tipo_vehiculo" not in ctx.slots
    assert memory_spy.updated_slots[-1] == {"modalidad": "ventanilla_virtual"}
