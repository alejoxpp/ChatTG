"""Pruebas unitarias para mejoras de calidad RAG, clasificación y formateo."""

from unittest.mock import AsyncMock, Mock

import pytest
from langchain_core.messages import AIMessage

from app.core.config import Settings
from app.domain.entities.chat import Chunk
from app.domain.schemas.chat import AnswerContext
from app.infrastructure.ai import langchain_classifier, langchain_rag
from app.infrastructure.ai.output_formatter import clean_chat_output


def test_clean_chat_output_normaliza_siglas_oficiales() -> None:
    """Normaliza siglas oficiales sin alterar palabras comunes vecinas."""
    raw = (
        "### Requisitos\n"
        "Debe estar inscrito en el sistema RuNT, validar multas en el sistema simit, "
        "tener soat vigente, pasar por sicov, revisar dijin y pagar por pse."
    )
    cleaned = clean_chat_output(raw)
    assert "#" not in cleaned
    assert "sistema RUNT" in cleaned
    assert "sistema SIMIT" in cleaned
    assert "tener SOAT vigente" in cleaned
    assert "SICOV" in cleaned
    assert "DIJÍN" in cleaned
    assert "PSE" in cleaned
    assert "inscrito" in cleaned


def test_rag_system_prompt_prohibe_citas_fantasma_y_jerga_literal() -> None:
    """Verifica reglas compactas contra citas fantasma, jerga literal y corchetes."""
    prompt = langchain_rag._RAG_SYSTEM_TEMPLATE
    assert "Tarifario Oficial solo si entregas precios" in prompt
    assert "sin copiar jerga jurídica" in prompt
    assert "No imprimas corchetes de plantilla" in prompt


def test_classifier_prompt_mapea_lenguaje_ciudadano_a_tramites_especificos() -> None:
    """Verifica mapeo de sucesión, leasing, hurto, prenda y vigencia por edad."""
    fake_model = Mock()
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(
            langchain_classifier,
            "create_chat_model",
            Mock(return_value=fake_model),
        )
        classifier = langchain_classifier.LangChainQueryClassifier(Settings())

    system_text = classifier._prompt.messages[0].prompt.template
    assert "traspaso por sucesión o adjudicación" in system_text
    assert "traspaso unilateral de leasing" in system_text
    assert "traspaso a compañía de seguros por hurto" in system_text
    assert "levantamiento de alerta o gravamen a la propiedad" in system_text
    assert "renovación licencia de conducción requisitos y vigencia por edad" in system_text


@pytest.mark.asyncio
async def test_regresion_l03_renovacion_licencia_62_anos_sin_tarifario(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Caso L-03 simulado: incluye 5 años y RUNT, sin '#', 'RuNT' ni citar tarifario."""
    simulated_llm_response = AIMessage(
        content=(
            "### Renovación de licencia\n"
            "Con gusto le explico. A los 62 años, su licencia de conducción particular "
            "debe renovarse cada 5 años.\n\n"
            "Para realizar el trámite debe:\n"
            "- Estar inscrito y activo en el sistema RuNT.\n"
            "- Presentar certificado de examen médico vigente.\n"
            "- Estar a paz y salvo en el simit.\n\n"
            "Esta información corresponde al Artículo 5.2.2.6 de la Resolución "
            "20233040017145 de 2023."
        )
    )
    fake_model = Mock()
    fake_model.ainvoke = AsyncMock(return_value=simulated_llm_response)
    monkeypatch.setattr(
        langchain_rag,
        "create_chat_model",
        Mock(return_value=fake_model),
    )

    generator = langchain_rag.LangChainAnswerGenerator(Settings())
    monkeypatch.setattr(
        generator,
        "_chain",
        fake_model,
    )

    chunks = [
        Chunk(
            chunk_id=101,
            tenant_id="nacional",
            content=(
                "Artículo 5.2.2.6. Renovación de la licencia de conducción. "
                "Para vehículos de servicio particular entre 60 y 80 años, "
                "la vigencia será de 5 años. Requiere inscripción en el RUNT, "
                "examen físico, mental y de coordinación motriz y paz y salvo SIMIT."
            ),
            source="Resolución 20233040017145 de 2023",
            chunk_type="texto_legal",
            similarity=0.88,
        )
    ]
    context = AnswerContext(
        tenant_id="giron",
        query=(
            "Tengo 62 años y mi licencia es particular, "
            "¿cada cuánto debo renovarla y qué me piden?"
        ),
        chunks=chunks,
        turns=[],
        summary="",
        slots={"edad": "62", "servicio": "particular"},
        channel="web_widget",
    )

    answer = await generator.generate(context)

    assert "RUNT" in answer
    assert "SIMIT" in answer
    assert "5 años" in answer
    assert "#" not in answer
    assert "RuNT" not in answer
    assert "Tarifario Oficial de Girón" not in answer


def test_web_widget_normalizes_single_asterisks_and_necesitas() -> None:
    """Convierte *texto* a **texto** en web_widget sin dañar viñetas ni tuteo."""
    raw = (
        "*Renovación de Licencia de Tránsito*\n"
        "Para renovar su licencia, necesitas presentar:\n"
        "* Formato único de solicitud"
    )
    web_out = clean_chat_output(raw, channel="web_widget")
    assert "**Renovación de Licencia de Tránsito**" in web_out
    assert "necesita presentar:" in web_out
    assert "* Formato único de solicitud" in web_out

    wa_out = clean_chat_output("**Renovación**\nNecesitas traer cédula.", channel="whatsapp")
    assert "*Renovación*" in wa_out
    assert "**Renovación**" not in wa_out
    assert "Necesita traer cédula." in wa_out


@pytest.mark.asyncio
async def test_rag_omits_tariff_warning_when_not_asking_for_price(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No inyecta aviso de tarifa ausente si el ciudadano no preguntó por precio."""
    captured_inputs: list[dict[str, object]] = []

    class CapturingChain:
        async def ainvoke(self, payload: dict[str, object]) -> AIMessage:
            captured_inputs.append(payload)
            return AIMessage(content="Presente su documento de identidad.")

    monkeypatch.setattr(
        langchain_rag,
        "create_chat_model",
        Mock(return_value=lambda _: AIMessage(content="ok")),
    )
    generator = langchain_rag.LangChainAnswerGenerator(Settings())
    monkeypatch.setattr(generator, "_chain", CapturingChain())

    chunks = [
        Chunk(
            chunk_id=201,
            tenant_id="nacional",
            content="Artículo 5.3.1. Requisitos de matrícula.",
            source="Resolución 20233040017145 de 2023",
            chunk_type="texto_legal",
            similarity=0.85,
        )
    ]

    await generator.generate(
        AnswerContext(
            tenant_id="giron",
            query="¿Qué necesito para renovar mi licencia?",
            chunks=chunks,
            asks_for_price=False,
        )
    )
    assert "[AVISO DE RIGOR:" not in str(captured_inputs[-1]["context"])

    await generator.generate(
        AnswerContext(
            tenant_id="giron",
            query="¿Cuánto cuesta renovar mi licencia?",
            chunks=chunks,
            asks_for_price=True,
        )
    )
    assert "[AVISO DE RIGOR:" in str(captured_inputs[-1]["context"])
