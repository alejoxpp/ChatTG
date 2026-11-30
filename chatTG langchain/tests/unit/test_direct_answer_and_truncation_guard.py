"""Pruebas de regresión para respuesta directa, anti-duplicación y truncamiento."""

from unittest.mock import Mock

import pytest
from langchain_core.messages import AIMessage

from app.core.config import Settings
from app.domain.entities.chat import Chunk
from app.domain.schemas.chat import AnswerContext, QueryClassification, ResponseStyle
from app.infrastructure.ai import langchain_rag
from app.infrastructure.ai.output_formatter import repair_truncated_output
from app.infrastructure.database.pgvector_retriever import build_spanish_or_tsquery


def test_query_classification_response_style_schema() -> None:
    """Verifica el campo response_style con default 'direct_answer' y sus 4 valores."""
    default_cls = QueryClassification(
        in_domain=True,
        prompt_injection=False,
        needs_clarification=False,
    )
    assert default_cls.response_style == "direct_answer"

    valid_styles: tuple[ResponseStyle, ...] = (
        "direct_answer",
        "tariff_only",
        "requirements_guide",
        "follow_up",
    )
    for style in valid_styles:
        item = QueryClassification(
            in_domain=True,
            prompt_injection=False,
            needs_clarification=False,
            response_style=style,
        )
        assert item.response_style == style


def test_rag_prompt_removes_duplicate_two_section_template() -> None:
    """Verifica que el prompt de RAG_MODEL prohíbe dividir en dos listas repetitivas."""
    template = langchain_rag._RAG_SYSTEM_TEMPLATE
    assert "NUNCA dividas la respuesta en dos listas que repitan los mismos puntos" in template
    assert "no separes 'Qué debe presentar' de 'Validaciones en el sistema'" in template
    assert "respóndela en la primera oración citando el artículo exacto" in template


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("style", "expected_fragment"),
    [
        ("direct_answer", "Responde primero de forma directa"),
        ("tariff_only", "valor exacto en COP"),
        ("requirements_guide", "UNA sola lista unificada de máximo 5 viñetas"),
        ("follow_up", "Continúa directamente sobre el turno anterior"),
    ],
)
async def test_rag_injects_dynamic_style_guide(
    monkeypatch: pytest.MonkeyPatch,
    style: ResponseStyle,
    expected_fragment: str,
) -> None:
    """Verifica que LangChainAnswerGenerator inyecta la guía según response_style."""
    captured: list[dict[str, object]] = []

    class CapturingChain:
        async def ainvoke(self, payload: dict[str, object]) -> AIMessage:
            captured.append(payload)
            return AIMessage(content="Sí, debe actualizar su licencia según el Artículo 5.2.2.3.")

    monkeypatch.setattr(
        langchain_rag,
        "create_chat_model",
        Mock(return_value=lambda _: AIMessage(content="ok")),
    )
    generator = langchain_rag.LangChainAnswerGenerator(Settings())
    monkeypatch.setattr(generator, "_chain", CapturingChain())

    chunks = [
        Chunk(
            chunk_id=686,
            tenant_id="nacional",
            content="Artículo 5.2.2.3. Cambio de licencia por mayoría de edad.",
            source="Resolución 20233040017145 de 2023",
            chunk_type="texto_legal",
            similarity=0.82,
        )
    ]

    await generator.generate(
        AnswerContext(
            tenant_id="giron",
            query="¿Tengo que renovar mi licencia al cumplir 18 años?",
            chunks=chunks,
            response_style=style,
        )
    )

    assert expected_fragment in str(captured[-1]["style_hint"])


def test_repair_truncated_output_handles_cut_and_complete_text() -> None:
    """Repara líneas cortadas abruptamente sin alterar respuestas completas."""
    truncated = (
        "Para renovar su licencia tenga en cuenta:\n"
        "1. Verificar su inscripción en el RUNT.\n"
        "2. El Organismo verificará el pago a favor del Organismo"
    )
    repaired, was_truncated = repair_truncated_output(truncated)
    assert was_truncated is True
    assert repaired == (
        "Para renovar su licencia tenga en cuenta:\n"
        "1. Verificar su inscripción en el RUNT."
    )

    complete = (
        "Sí, al cumplir 18 años debe actualizar su licencia. "
        "Esta información corresponde al Artículo X."
    )
    untouched, was_truncated_complete = repair_truncated_output(complete)
    assert was_truncated_complete is False
    assert untouched == complete


def test_build_spanish_or_tsquery_preserves_age_and_conditions() -> None:
    """Conserva términos clave y el número '18' en consultas de mayoría de edad."""
    tsq = build_spanish_or_tsquery(
        "saque mi licencia cuando era menor de edad y ya tengo 18, tengo que renovarla?"
    )
    terms = set(tsq.split(" | "))
    assert {"licencia", "menor", "edad", "18", "renovarla"}.issubset(terms)
