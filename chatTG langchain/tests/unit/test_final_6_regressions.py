"""Pruebas unitarias para los 6 fallos finales (J-04, C-01, N-05, N-03, N-02, C-02, C-03)."""

import uuid
from typing import Any

import pytest

from app.application.services.chat_orchestrator import ChatOrchestratorService
from app.domain.entities.chat import Chunk, SessionMemory
from app.domain.schemas.chat import AnswerContext, ChatRequest, QueryClassification
from app.infrastructure.ai import langchain_rag
from app.infrastructure.ai.noop_reranker import NoOpReranker
from app.infrastructure.ai.output_formatter import (
    clean_chat_output,
    extract_fallback_signal,
)
from app.infrastructure.security.regex_pii_sanitizer import RegexPIISanitizer
from scripts.ingest_documents import _clean_ocr_5226, split_article_5_3_7_1


def test_j04_flexible_fallback_vs_n09_mixed() -> None:
    """J-04 con palabras intermedias marca fallback; N-09 con tarifa sigue ok."""
    _, is_fb_j04 = extract_fallback_signal(
        "Lo siento, pero no tengo la información específica sobre el curso "
        "pedagógico para obtener el 50% de descuento."
    )
    assert is_fb_j04 is True

    _, is_fb_n09 = extract_fallback_signal(
        "El valor del certificado de tradición es de $89.776 COP. "
        "No tengo la información específica sobre la licencia C1."
    )
    assert is_fb_n09 is False


class _MemoryFake:
    def __init__(self) -> None:
        self.slots: dict[str, Any] = {}

    async def load(self, session_id: str, tenant_id: str) -> SessionMemory:
        return SessionMemory(
            session_id=session_id,
            tenant_id=tenant_id,
            turns=[],
            extracted_slots=dict(self.slots),
            summary="",
        )

    async def save_turns(
        self, session_id: str, tenant_id: str, user_msg: str, assistant_msg: str
    ) -> None:
        return None

    async def update_slots(
        self, session_id: str, tenant_id: str, slots: dict[str, Any]
    ) -> None:
        self.slots.update(slots)

    async def update_summary(
        self, session_id: str, tenant_id: str, summary: str
    ) -> None:
        return None


class _ClassifierFixed:
    def __init__(self, cls: QueryClassification) -> None:
        self._cls = cls

    async def classify(self, query: str, memory: SessionMemory) -> QueryClassification:
        return self._cls


class _RetrieverFixed:
    async def retrieve(
        self,
        tenant_id: str,
        query: str,
        tramite: str | None,
        limit: int,
        include_tariffs: bool = True,
        prioritize_tariffs: bool = False,
        vehicle_class: str | None = None,
        sub_intent: str | None = None,
    ) -> list[Chunk]:
        return [
            Chunk(
                chunk_id=777,
                tenant_id="giron",
                content="| Traspaso | Motocicleta (MOTO) | $178.521 COP |",
                source="Tarifario Oficial de Tránsito de Girón",
                chunk_type="tabla_tarifa",
                similarity=0.95,
            )
        ]


class _GeneratorCapture:
    def __init__(self) -> None:
        self.contexts: list[AnswerContext] = []

    async def generate(self, context: AnswerContext) -> str:
        self.contexts.append(context)
        return "El traspaso de motocicleta cuesta $178.521 COP."


@pytest.mark.asyncio
async def test_c01_n05_mixed_query_uses_requirements_and_tariff_style() -> None:
    """Cuando asks_for_price y asks_for_requirements son True, usa requirements_and_tariff."""
    gen = _GeneratorCapture()
    orchestrator = ChatOrchestratorService(
        sanitizer=RegexPIISanitizer(),
        memory=_MemoryFake(),
        classifier=_ClassifierFixed(
            QueryClassification(
                in_domain=True,
                prompt_injection=False,
                needs_clarification=False,
                tramite="traspaso",
                tipo_vehiculo="MOTO",
                asks_for_price=True,
                asks_for_requirements=True,
                response_style="requirements_guide",
                rewritten_query="traspaso motocicleta",
            )
        ),
        retriever=_RetrieverFixed(),
        reranker=NoOpReranker(),
        generator=gen,
        min_similarity=0.20,
        retrieval_limit=4,
    )
    resp = await orchestrator.execute(
        ChatRequest(
            tenant_id="giron",
            session_id=uuid.uuid4(),
            channel="web_widget",
            message="compre una moto de segunda, q papeles necesito y cuanto sale?",
        )
    )
    assert resp.status == "ok"
    assert gen.contexts[0].response_style == "requirements_and_tariff"
    assert "PRIMERA oración" in langchain_rag._RESPONSE_STYLE_GUIDES["requirements_and_tariff"]


def test_rag_prompt_has_no_literal_copy_triggers() -> None:
    """El prompt de RAG_MODEL no contiene **usted** ni el literal 'No, porque...'."""
    prompt = langchain_rag._RAG_SYSTEM_TEMPLATE
    guide = langchain_rag._RESPONSE_STYLE_GUIDES["direct_answer"]
    assert "**usted**" not in prompt
    assert "'No, porque...'" not in prompt
    assert "'No, porque...'" not in guide


def test_output_formatter_fixes_bold_usted_improntas_trafico_and_tuteo() -> None:
    """Corrige **usted**, impresoras->improntas, licencia de tráfico y tuteo."""
    raw = (
        "Lo siento mucho, **usted** debe llevar las impresoras donde se registren los "
        "guarismos de motor y la licencia de tráfico.\n"
        "debe recordar que ya cumpliste 18 años, te sugiero actualizar tu nueva cédula."
    )
    cleaned = clean_chat_output(raw)
    assert "**usted**" not in cleaned
    assert "usted debe llevar las improntas" in cleaned
    assert "licencia de tránsito" in cleaned
    assert "Debe recordar" in cleaned
    assert "cumplió 18 años" in cleaned
    assert "le sugiero" in cleaned
    assert "su nueva cédula" in cleaned


def test_sub_chunking_art_5_3_7_1_and_ocr_5_2_2_6() -> None:
    """Separa Art. 5.3.7.1 por subtrámite y corrige (6o)/(8o)/(1o) en 5.2.2.6."""
    sample = (
        "[Norma: Res. 20233040017145 | Artículo: Artículo 5.3.7.1]\n\n"
        "1.Presentaciondedocumentos carroceria...\n"
        "3.Cuandocorrespondaaunaconversionagasnaturaldeunvehiculo GNV.\n"
        "verificaralafacturaelectronicadeventa motor sustituto.\n"
        "5.Cuandocorrespondaauncambiodecolor rojo.\n"
        "8.ElOrganismodeTransito validara SOAT y SIMIT."
    )
    base_meta: dict[str, str | int | None] = {
        "articulo": "5.3.7.1",
        "tramite": "cambio_caracteristicas",
    }
    sub_chunks = split_article_5_3_7_1(sample, base_meta)
    by_sub = {meta["sub_tramite"]: text for _, text, meta in sub_chunks}
    assert "combustible" in by_sub
    assert "motor" in by_sub
    assert "carroceria" in by_sub
    assert "gasnatural" in by_sub["combustible"]
    assert "motor sustituto" not in by_sub["combustible"]
    assert "carroceria" not in by_sub["combustible"]

    fixed_5226 = _clean_ocr_5226("diez（1o)anos menores de (6o)anos entre (6o)y(8o)anios")
    assert "(10)" in fixed_5226
    assert "(60)" in fixed_5226
    assert "(80)" in fixed_5226
    assert "años" in fixed_5226
