"""Pruebas unitarias para la ingesta y consulta de los nuevos documentos oficiales.

Valida los 4 escenarios críticos de la Fase 3:
1. Checksum aritmético y tarifas exactas de traspaso en ``tarifas_giron_limpio.md``.
2. Limpieza de encabezados/preámbulo/firmas y separación por artículo en
   ``resolucion_mt_parser.py`` (``5.3.2.1`` traspaso vs ``5.2.2.1`` licencia).
3. Consulta sobre licencia de conducción B1: clasifica como ``licencia_conduccion``
   y recupera requisitos del Art. ``5.2.2.1`` sin inventar tarifa inexistente.
4. Consulta sobre traspaso de motocicleta en Girón: prioriza Art. ``5.3.2.1``
   (``nacional``) y la tabla ``MOTO`` (``giron``, ``$178.521 COP``).
"""

from pathlib import Path
from unittest.mock import patch

import pytest
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

from app.application.services.chat_orchestrator import ChatOrchestratorService
from app.core.config import Settings
from app.domain.entities.chat import Chunk
from app.domain.schemas.chat import QueryClassification
from app.infrastructure.ai.langchain_classifier import _classify_deterministic
from app.infrastructure.ai.langchain_rag import LangChainAnswerGenerator
from app.infrastructure.security.regex_pii_sanitizer import RegexPIISanitizer
from scripts.parsers.resolucion_mt_parser import (
    clean_resolucion_text,
    map_article_to_tramite,
)
from scripts.parsers.tarifas_giron_parser import parse_tarifas_pdf, validate_checksums
from tests.unit.test_orchestrator_traspaso import (
    FakeAnswerGenerator,
    FakeClassifier,
    FakeMemory,
    FakeReranker,
    FakeRetriever,
    build_request,
    build_service,
)


def test_tarifas_giron_checksum_y_valores_ancla_traspaso() -> None:
    """Valida que reporte_tarifas.pdf pasa 100% el checksum y conserva los 4 anclas."""
    pdf_path = Path("data/documentos/reporte_tarifas.pdf")
    rows, unparsed = parse_tarifas_pdf(pdf_path)
    valid, alerts = validate_checksums(rows)

    assert len(rows) == 100
    assert len(valid) == 100
    assert len(alerts) == 0
    assert len(unparsed) == 0

    expected = {
        "AUTO": 283004,
        "MOTO": 178521,
        "MAQ": 248210,
        "SEMI": 283004,
    }
    for clase, total_esperado in expected.items():
        row = next(
            r for r in valid if r.clase == clase and r.tramite.lower() == "traspaso"
        )
        assert row.total == total_esperado
        assert row.tramite_key == "traspaso"

    md_path = Path("data/processed/tarifas_giron_limpio.md")
    if md_path.is_file():
        md_text = md_path.read_text(encoding="utf-8")
        assert "$283.004 COP" in md_text
        assert "$178.521 COP" in md_text
        assert "$248.210 COP" in md_text
        assert "No incluye tarifas de licencias de conducción" in md_text


def test_resolucion_mt_limpia_ruido_y_separa_articulos_5_3_2_1_y_5_2_2_1() -> None:
    """Verifica limpieza de encabezados, CONSIDERANDO, firmas y mapeo por artículo."""
    fake_pages = [
        (
            "MINISTERIO DE TRANSPORTE\n"
            "RESOLUCIÓN NÚMERO 20233040017145\n"
            "de 28-04-2023\n"
            '"Por la cual se modifica la Resolución 20223040045295 de 2022 y se dictan\n'
            "disposiciones para la correcta y amplia implementación de la política de\n"
            'Simplificación y racionalización de Trámites"\n'
            "CONSIDERANDO\n"
            "Que la Ley 769 de 2002 establece...\n"
            "Artículo 5.1.1. Objeto del capítulo.\n"
            "Artículo 18. Sustitúyase la Sección 2 del Capítulo 2:\n"
            "Artículo 5.2.2.1. Requisitos y procedimiento licencia.\n"
            "1. Verificación en RUNT.\n"
            "Artículo 22. Sustitúyase la Sección 2 del Capítulo 3:\n"
            "Artículo 5.3.2.1. Procedimiento y requisitos de traspaso.\n"
            "1. Verificación de transferencia.\n"
            "PUBLÍQUESE Y CÚMPLASE\n"
            "V.B. Viceministro"
        )
    ]
    cleaned = clean_resolucion_text(fake_pages)
    assert "CONSIDERANDO" not in cleaned
    assert "PUBLÍQUESE Y CÚMPLASE" not in cleaned
    assert "RESOLUCIÓN NÚMERO 20233040017145" not in cleaned
    assert "Artículo 5.2.2.1." in cleaned
    assert "Artículo 5.3.2.1." in cleaned
    assert map_article_to_tramite("5.2.2.1") == "licencia_conduccion"
    assert map_article_to_tramite("5.3.2.1") == "traspaso"


@pytest.mark.asyncio
async def test_consulta_licencia_b1_recupera_art_5_2_2_1_sin_inventar_tarifa() -> None:
    """Consulta sobre licencia B1 usa llave licencia_conduccion y no inventa tarifa."""
    clasif = _classify_deterministic(
        "¿Qué requisitos necesito para expedir licencia de conducción B1?"
    )
    assert clasif.tramite == "licencia_conduccion"
    assert clasif.needs_clarification is False

    chunk_licencia = Chunk(
        chunk_id=101,
        tenant_id="nacional",
        content=(
            "[Norma: Resolución 20233040017145 de 2023 | Alcance: Nacional | "
            "Artículo: Artículo 5.2.2.1 | Trámite: licencia_conduccion]\n\n"
            "Artículo 5.2.2.1. Requisitos y procedimiento: 1. Inscripción RUNT, "
            "2. Certificado CRC, 3. Certificado CEA, 4. Paz y salvo SIMIT."
        ),
        source="Resolución 20233040017145 de 2023",
        chunk_type="texto_legal",
        similarity=0.88,
        metadata={"tramite": "licencia_conduccion", "articulo": "5.2.2.1"},
    )

    mock_rag = RunnableLambda(
        lambda _: AIMessage(
            content=(
                "Para expedir su licencia de conducción B1 según el Artículo 5.2.2.1 de la "
                "Resolución 20233040017145 de 2023 requiere inscripción en RUNT, certificado "
                "CRC, certificado CEA y paz y salvo SIMIT. El tarifario actual no incluye el "
                "valor de licencias; confírmelo en la ventanilla de Tránsito de Girón."
            )
        )
    )
    settings = Settings(_env_file=None, rag_model="test", llm_factory="unused")
    with patch(
        "app.infrastructure.ai.langchain_rag.create_chat_model", return_value=mock_rag
    ):
        generator = LangChainAnswerGenerator(settings)

    service = ChatOrchestratorService(
        sanitizer=RegexPIISanitizer(),
        classifier=FakeClassifier(clasif),
        retriever=FakeRetriever([chunk_licencia]),
        reranker=FakeReranker(),
        generator=generator,
        memory=FakeMemory(),
        min_similarity=0.20,
        retrieval_limit=6,
    )

    response = await service.execute(
        build_request("¿Qué requisitos necesito para expedir licencia de conducción B1?")
    )

    assert response.status == "ok"
    assert "5.2.2.1" in response.answer
    assert "$283.004" not in response.answer
    assert "Resolución 20233040017145 de 2023" in response.sources


@pytest.mark.asyncio
async def test_traspaso_moto_giron_prioriza_art_5_3_2_1_y_tarifa_moto() -> None:
    """Consulta de traspaso de motocicleta combina Art. 5.3.2.1 y tabla MOTO ($178.521)."""
    chunks = [
        Chunk(
            chunk_id=201,
            tenant_id="nacional",
            content=(
                "Artículo 5.3.2.1. Traspaso de propiedad: Solicitud de trámite, "
                "contrato de compraventa, código QR o improntas, SOAT, RTM y SIMIT."
            ),
            source="Resolución 20233040017145 de 2023",
            chunk_type="texto_legal",
            similarity=0.91,
            metadata={"tramite": "traspaso", "articulo": "5.3.2.1"},
        ),
        Chunk(
            chunk_id=202,
            tenant_id="giron",
            content="| Traspaso | traspaso | Motocicleta (MOTO) | $178.521 COP |",
            source="Tarifario Oficial de Tránsito de Girón",
            chunk_type="tabla_tarifa",
            similarity=0.86,
            metadata={"clase_vehicular": "MOTO"},
        ),
    ]

    generator = FakeAnswerGenerator(
        "El traspaso de una motocicleta en Girón cuesta $178.521 COP y se rige por "
        "el Artículo 5.3.2.1 de la Resolución 20233040017145 de 2023."
    )
    service = build_service(
        classifier=FakeClassifier(
            QueryClassification(
                in_domain=True,
                prompt_injection=False,
                needs_clarification=False,
                tramite="traspaso",
                slots={"tipo_vehiculo": "motocicleta"},
            )
        ),
        retriever=FakeRetriever(chunks),
        generator=generator,
    )

    response = await service.execute(
        build_request("¿Cuánto cuesta y qué necesito para traspaso de moto en Girón?")
    )

    assert response.status == "ok"
    assert "$178.521" in response.answer
    assert "5.3.2.1" in response.answer
    assert response.sources == [
        "Resolución 20233040017145 de 2023",
        "Tarifario Oficial de Tránsito de Girón",
    ]
