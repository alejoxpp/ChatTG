"""Pruebas unitarias para búsqueda léxica OR (H-02) y filtro de pertinencia."""

from unittest.mock import Mock

import pytest

from app.core.config import Settings
from app.infrastructure.ai import langchain_classifier, langchain_rag
from app.infrastructure.database.pgvector_retriever import (
    HYBRID_SEARCH_SQL,
    build_spanish_or_tsquery,
)


def test_build_spanish_or_tsquery_caso_h02() -> None:
    """Caso H-02: conserva siglas, normas, años y remolque unidos con '|' sin símbolos."""
    query = (
        "¿Qué exige el CEPD o el protocolo de Montreal y cómo aplica "
        "la Ley 488 de 1998 a un remolque?"
    )
    ts_query = build_spanish_or_tsquery(query)
    terms = ts_query.split(" | ")

    assert " | " in ts_query
    for expected in ("cepd", "montreal", "488", "1998", "remolque"):
        assert expected in terms
    for forbidden in ("?", "¿", "&", "!", "(", ")", ":", "'"):
        assert forbidden not in ts_query


def test_build_spanish_or_tsquery_seguridad_y_stopwords() -> None:
    """Sanea operadores de to_tsquery y retorna vacío ante solo stopwords."""
    malicious = "traspaso & | ! ( ) : ' ; --"
    assert build_spanish_or_tsquery(malicious) == "traspaso"

    only_stopwords = "¿Qué y cómo para del las los una uno con por sobre?"
    assert build_spanish_or_tsquery(only_stopwords) == ""


def test_prompts_conservan_siglas_y_prohiben_resumir_fuera_de_tema() -> None:
    """Valida reglas H-02 en los prompts de FAST_MODEL y RAG_MODEL."""
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(
            langchain_classifier,
            "create_chat_model",
            Mock(return_value=Mock()),
        )
        classifier = langchain_classifier.LangChainQueryClassifier(Settings())

    classifier_prompt = classifier._prompt.messages[0].prompt.template
    assert "PROHIBIDO eliminar siglas, leyes, decretos, acuerdos" in classifier_prompt
    assert "CEPD" in classifier_prompt
    assert "TODAS las partes de preguntas compuestas" in classifier_prompt

    rag_prompt = langchain_rag._RAG_SYSTEM_TEMPLATE
    assert "PRIORIDAD DE RESPUESTA" in rag_prompt
    assert "[SIN_EVIDENCIA]" in rag_prompt
    assert "REGLAS ESENCIALES DE VERACIDAD" in rag_prompt
    assert "No inventes cifras" in rag_prompt


def test_hybrid_search_sql_usa_to_tsquery_y_aislamiento_multitenant() -> None:
    """Verifica to_tsquery('spanish', :lexical_query), filtro tenant y no exclusión léxica."""
    sql_text = str(HYBRID_SEARCH_SQL)
    assert "to_tsquery('spanish', :lexical_query)" in sql_text
    assert "tenant_id IN ('nacional', :tenant_id)" in sql_text
    assert "vigencia_activa = true" in sql_text
    assert "s.similarity >= :min_similarity OR f.lexical_score >= :min_lexical_score" in sql_text
