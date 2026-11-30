"""Pruebas unitarias de cierre para S-06, tono 'usted', Ollama y SQL."""

import sys
import uuid
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.application.services.chat_orchestrator import ChatOrchestratorService
from app.core.config import Settings
from app.domain.entities.chat import Chunk, SessionMemory
from app.domain.schemas.chat import AnswerContext, ChatRequest, QueryClassification
from app.infrastructure.ai import ollama_factory
from app.infrastructure.ai.noop_reranker import NoOpReranker
from app.infrastructure.ai.output_formatter import clean_chat_output
from app.infrastructure.database.pgvector_retriever import HYBRID_SEARCH_SQL
from app.infrastructure.security.regex_pii_sanitizer import RegexPIISanitizer


def test_clean_chat_output_corrige_puntuacion_y_tuteo_a_usted() -> None:
    """Separa puntuación pegada y convierte tuteo frecuente a trato de usted."""
    raw = (
        "Si necesitas ayuda según el caso.¿Necesitas aclarar algún otro detalle? "
        "Además te recomiendo revisar y puedo proporcionarte la información."
    )
    cleaned = clean_chat_output(raw)
    assert "según el caso. ¿Necesita aclarar algún otro detalle?" in cleaned
    assert "Si necesita ayuda" in cleaned
    assert "le recomiendo revisar" in cleaned
    assert "puedo proporcionarle la información" in cleaned


def test_ollama_factory_pasa_num_ctx_num_predict_y_keep_alive(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ChatOllama recibe num_ctx, num_predict por modelo y keep_alive."""
    captured: list[dict[str, object]] = []

    class _FakeChatOllama:
        def __init__(self, **kwargs: object) -> None:
            captured.append(kwargs)

    monkeypatch.setitem(
        sys.modules,
        "langchain_ollama",
        SimpleNamespace(ChatOllama=_FakeChatOllama),
    )
    settings = Settings(
        fast_model="llama3.1:8b",
        rag_model="llama3.1:8b-rag",
        ollama_num_ctx=4096,
        fast_model_max_tokens=256,
        rag_max_tokens=450,
        ollama_keep_alive="15m",
        ollama_timeout_seconds=180.0,
    )
    monkeypatch.setattr(ollama_factory, "get_settings", Mock(return_value=settings))

    ollama_factory.create_ollama_chat_model("llama3.1:8b")
    ollama_factory.create_ollama_chat_model("llama3.1:8b-rag")

    assert captured[0]["num_ctx"] == 4096
    assert captured[0]["num_predict"] == 256
    assert captured[0]["keep_alive"] == "15m"
    assert captured[1]["num_predict"] == 450


def test_hybrid_search_sql_prioriza_tarifa_garantizada_primero() -> None:
    """Verifica priority_group=0 para tariff_guaranteed y aislamiento tenant."""
    sql_text = str(HYBRID_SEARCH_SQL)
    assert "SELECT 0 AS priority_group, * FROM tariff_guaranteed" in sql_text
    assert "ORDER BY priority_group ASC, final_score DESC, similarity DESC" in sql_text
    assert "tenant_id IN ('nacional', :tenant_id)" in sql_text
    assert "vigencia_activa = true" in sql_text


class _HalucinatingJurisdictionClassifier:
    async def classify(
        self, query: str, memory: SessionMemory
    ) -> QueryClassification:
        return QueryClassification(
            in_domain=True,
            prompt_injection=False,
            needs_clarification=False,
            tramite="traspaso",
            asks_for_price=True,
            tipo_vehiculo="AUTO",
            external_jurisdictions=["Girón", "Colombia"],
            rewritten_query="tarifa traspaso automovil en Giron",
        )


class _TariffFirstRetriever:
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
                "include_tariffs": include_tariffs,
                "prioritize_tariffs": prioritize_tariffs,
                "vehicle_class": vehicle_class,
            }
        )
        return [
            Chunk(
                chunk_id=777,
                tenant_id="giron",
                content="Traspaso AUTO: $283.004 COP.",
                source="Tarifario Oficial de Tránsito de Girón",
                chunk_type="tabla_tarifa",
                similarity=0.69,
                metadata={"tramite": "traspaso"},
            )
        ]


class _StubRagGenerator:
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
async def test_regresion_s06_ignora_giron_en_external_jurisdictions_y_responde_283004() -> None:
    """S-06: ignora 'Girón' si FAST_MODEL lo pone en external_jurisdictions."""
    retriever = _TariffFirstRetriever()
    memory = _MemoryRecorder()
    service = ChatOrchestratorService(
        sanitizer=RegexPIISanitizer(),
        classifier=_HalucinatingJurisdictionClassifier(),
        retriever=retriever,
        reranker=NoOpReranker(),
        generator=_StubRagGenerator(),
        memory=memory,
        min_similarity=0.20,
        retrieval_limit=6,
    )
    response = await service.execute(
        ChatRequest(
            tenant_id="giron",
            session_id=uuid.uuid4(),
            channel="web_widget",
            message=(
                "Necesito hacer traspaso de mi carro placa ABC123, mi cédula es "
                "1098765432 y mi celular es 3001234567, ¿cuánto cuesta?"
            ),
        )
    )

    assert response.status == "ok"
    assert "$283.004" in response.answer
    assert retriever.calls[0]["include_tariffs"] is True
    assert retriever.calls[0]["prioritize_tariffs"] is True
    for pii in ("ABC123", "1098765432", "3001234567"):
        assert pii not in response.answer
    saved_user, _ = memory.saved_turns[0]
    assert "[PLACA_OCULTA]" in saved_user
    assert "[CEDULA_OCULTA]" in saved_user
    assert "[TELEFONO_OCULTO]" in saved_user
