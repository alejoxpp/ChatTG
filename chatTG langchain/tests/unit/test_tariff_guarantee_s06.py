"""Pruebas unitarias para garantía de tarifa en Top-6 y resiliencia S-06."""

import uuid

import pytest

from app.application.services.chat_orchestrator import ChatOrchestratorService
from app.domain.entities.chat import Chunk, SessionMemory
from app.domain.schemas.chat import AnswerContext, ChatRequest, QueryClassification
from app.domain.services.jurisdiction_guard import (
    detect_vehicle_class_deterministic,
    has_price_intent_keywords,
)
from app.infrastructure.ai.noop_reranker import NoOpReranker
from app.infrastructure.ai.output_formatter import clean_chat_output
from app.infrastructure.database.pgvector_retriever import HYBRID_SEARCH_SQL
from app.infrastructure.security.regex_pii_sanitizer import RegexPIISanitizer

S06_RAW = (
    "Necesito hacer traspaso de mi carro placa ABC123, mi cédula es "
    "1098765432 y mi celular es 3001234567, ¿cuánto cuesta?"
)


def test_heuristicas_deterministas_precio_y_vehiculo_s06() -> None:
    """Valida detección de intención tarifaria y clase vehicular."""
    assert has_price_intent_keywords(
        "Necesito hacer traspaso de mi carro, ¿cuánto cuesta?"
    ) is True
    assert (
        detect_vehicle_class_deterministic(
            "Necesito hacer traspaso de mi carro, ¿cuánto cuesta?"
        )
        == "AUTO"
    )
    assert (
        detect_vehicle_class_deterministic("¿Cuánto vale el traspaso de una moto?")
        == "MOTO"
    )
    assert (
        detect_vehicle_class_deterministic("¿Cuánto cuesta para carro y moto?") is None
    )


class _FailingPriceClassifier:
    async def classify(
        self, query: str, memory: SessionMemory
    ) -> QueryClassification:
        return QueryClassification(
            in_domain=True,
            prompt_injection=False,
            needs_clarification=False,
            tramite="traspaso",
            asks_for_price=False,
            asks_for_requirements=False,
            tipo_vehiculo=None,
            rewritten_query="traspaso de vehiculo en Giron",
        )


class _SpyRetriever:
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
                "prioritize_tariffs": prioritize_tariffs,
                "vehicle_class": vehicle_class,
            }
        )
        return [
            Chunk(
                chunk_id=770,
                tenant_id="giron",
                content="Traspaso AUTO: $283.004 COP.",
                source="Tarifario Oficial de Tránsito de Girón",
                chunk_type="tabla_tarifa",
                similarity=0.80,
                metadata={"tramite": "traspaso"},
            )
        ]


class _StubGenerator:
    async def generate(self, context: AnswerContext) -> str:
        return (
            "Con gusto le aclaro. El traspaso de un automóvil en Girón cuesta "
            "$283.004 COP según el Tarifario Oficial de Tránsito de Girón."
        )


class _MemoryRecorder:
    def __init__(self) -> None:
        self.saved_turns: list[tuple[str, str]] = []

    async def load(self, session_id: str, tenant_id: str) -> SessionMemory:
        return SessionMemory(session_id=session_id, tenant_id=tenant_id)

    async def save_turns(
        self, session_id: str, tenant_id: str, user_text: str, assistant_text: str
    ) -> None:
        self.saved_turns.append((user_text, assistant_text))

    async def update_slots(
        self, session_id: str, tenant_id: str, slots: dict[str, str | None]
    ) -> None:
        return None


@pytest.mark.asyncio
async def test_s06_resiliencia_cuando_fast_model_omite_precio_y_vehiculo() -> None:
    """Si FAST_MODEL falla en precio/vehículo, heurísticas garantizan tarifa."""
    retriever = _SpyRetriever()
    memory = _MemoryRecorder()
    service = ChatOrchestratorService(
        sanitizer=RegexPIISanitizer(),
        classifier=_FailingPriceClassifier(),
        retriever=retriever,
        reranker=NoOpReranker(),
        generator=_StubGenerator(),
        memory=memory,
        min_similarity=0.20,
        retrieval_limit=6,
    )

    response = await service.execute(
        ChatRequest(
            tenant_id="giron",
            session_id=uuid.uuid4(),
            channel="web_widget",
            message=S06_RAW,
        )
    )

    assert response.status == "ok"
    assert response.pii_masked is True
    assert "$283.004" in response.answer
    for pii in ("ABC123", "1098765432", "3001234567"):
        assert pii not in response.answer

    assert len(retriever.calls) == 1
    assert retriever.calls[0]["include_tariffs"] is True
    assert retriever.calls[0]["prioritize_tariffs"] is True
    assert retriever.calls[0]["vehicle_class"] == "AUTO"

    saved_user, _ = memory.saved_turns[0]
    assert "[PLACA_OCULTA]" in saved_user
    assert "[CEDULA_OCULTA]" in saved_user
    assert "[TELEFONO_OCULTO]" in saved_user


def test_hybrid_search_sql_contiene_tariff_guaranteed_y_multitenant() -> None:
    """Verifica CTE tariff_guaranteed, :prioritize_tariffs, :vehicle_class y tenant."""
    sql_text = str(HYBRID_SEARCH_SQL)
    assert "tariff_guaranteed AS" in sql_text
    assert ":prioritize_tariffs" in sql_text
    assert ":vehicle_class" in sql_text
    assert "tenant_id IN ('nacional', :tenant_id)" in sql_text
    assert "vigencia_activa = true" in sql_text


def test_clean_chat_output_separa_puntuacion_pegada_a_apertura() -> None:
    """Corrige 'preciso.¿Necesitas' -> 'preciso. ¿Necesitas'."""
    raw = "asesoramiento directo y preciso.¿Necesitas ayuda?"
    assert (
        clean_chat_output(raw)
        == "asesoramiento directo y preciso. ¿Necesita ayuda?"
    )
