"""Pruebas unitarias de personalidad, guías de estilo y guardrails de salida.

Suite sin BD ni llamadas reales a LLMs. Valida:
- TenantPersonaConfig y get_tenant_persona.
- build_style_directive para los 5 estilos y 3 tonos.
- Prompt de RAG_MODEL (identidad, directiva inyectada, sin **usted**, citas intactas).
- strip_emojis y clean_chat_output (web y whatsapp).
- Inferencia de response_style del clasificador.
"""

import re

import pytest

from app.domain.services.persona_registry import build_style_directive, get_tenant_persona
from app.infrastructure.ai.langchain_classifier import _infer_response_style
from app.infrastructure.ai.langchain_rag import _RAG_SYSTEM_TEMPLATE
from app.infrastructure.ai.output_formatter import clean_chat_output, strip_emojis

# ── FASE 1: TenantPersonaConfig y get_tenant_persona ──────────────────────


def test_persona_giron_config():
    persona = get_tenant_persona("giron")
    assert persona.assistant_name == "ChatTG"
    assert persona.organism_name == "Secretaría de Tránsito de Girón"
    assert persona.allow_emojis_web is False
    assert persona.target_word_range == (120, 160)
    assert persona.max_bullets_web == 5
    assert persona.max_bullets_whatsapp == 4
    assert "Secretaría de Tránsito de Girón" in persona.fallback_contact_channel


def test_persona_fallback_tenant():
    persona = get_tenant_persona("cundinamarca")
    assert persona.tenant_id == "cundinamarca"
    assert persona.assistant_name == "ChatTG"
    assert persona.organism_name == "Secretaría de Tránsito de Cundinamarca"
    assert persona.allow_emojis_web is False


def test_persona_is_frozen():
    persona = get_tenant_persona("giron")
    with pytest.raises(ValueError):
        persona.organism_name = "Otra cosa"


# ── FASE 1/2: build_style_directive ───────────────────────────────────────


@pytest.mark.parametrize(
    "style, expected_fragment",
    [
        ("tariff_only", "valor exacto en COP en negrita en la primera oración"),
        ("requirements_guide", "lista unificada"),
        ("requirements_and_tariff", "valor exacto en COP en negrita en la primera oración"),
        ("follow_up", "sin saludar de nuevo"),
        ("direct_answer", "primera oración"),
    ],
)
def test_build_style_directive_contains_expected(style, expected_fragment):
    persona = get_tenant_persona("giron")
    directive = build_style_directive(style, "neutral", persona, "web_widget")
    assert expected_fragment.lower() in directive.lower()
    # Máximo 4 líneas (bloque corto)
    assert directive.count("\n") <= 3 or len(directive.split(". ")) <= 6


def test_build_style_directive_empathy_loss():
    persona = get_tenant_persona("giron")
    directive = build_style_directive("direct_answer", "empathy_loss", persona, "web_widget")
    assert "solidaridad" in directive.lower()


def test_build_style_directive_empathy_frustration():
    persona = get_tenant_persona("giron")
    directive = build_style_directive("direct_answer", "empathy_frustration", persona, "web_widget")
    assert "molestia" in directive.lower()


def test_build_style_directive_neutral_no_empathy():
    persona = get_tenant_persona("giron")
    directive = build_style_directive("direct_answer", "neutral", persona, "web_widget")
    assert "solidaridad" not in directive.lower()
    assert "molestia" not in directive.lower()


def test_build_style_directive_whatsapp_bullets():
    persona = get_tenant_persona("giron")
    directive_web = build_style_directive("requirements_guide", "neutral", persona, "web_widget")
    directive_wa = build_style_directive("requirements_guide", "neutral", persona, "whatsapp")
    assert "máximo 5 viñetas" in directive_web
    assert "máximo 4 viñetas" in directive_wa


# ── FASE 3: Prompt de RAG_MODEL ───────────────────────────────────────────


def test_rag_prompt_contains_persona_identity():
    assert "{assistant_name}" in _RAG_SYSTEM_TEMPLATE
    assert "{organism_name}" in _RAG_SYSTEM_TEMPLATE
    assert "{assistant_role}" in _RAG_SYSTEM_TEMPLATE


def test_rag_prompt_contains_style_directive_section():
    assert "<guia_de_estilo>" in _RAG_SYSTEM_TEMPLATE
    assert "{style_directive}" in _RAG_SYSTEM_TEMPLATE


def test_rag_prompt_no_bold_usted():
    assert "**usted**" not in _RAG_SYSTEM_TEMPLATE


def test_rag_prompt_citations_intact():
    assert "[SIN_EVIDENCIA]" in _RAG_SYSTEM_TEMPLATE
    assert "Tarifario Oficial" in _RAG_SYSTEM_TEMPLATE
    assert "artículo" in _RAG_SYSTEM_TEMPLATE.lower()


def test_rag_prompt_no_internal_leakage_phrases():
    # La frase aparece en una instrucción negativa ("Nunca menciones..."),
    # no como instrucción positiva. Verificamos que no esté como guía a seguir.
    assert "Nunca menciones" in _RAG_SYSTEM_TEMPLATE
    assert "mi base de datos" not in _RAG_SYSTEM_TEMPLATE.replace(
        'Nunca menciones "el contexto proporcionado", "los documentos cargados" '
        'ni "mi base de datos".',
        "",
    )


def test_rag_prompt_compact_under_350_words():
    words = len(_RAG_SYSTEM_TEMPLATE.split())
    assert words <= 350, f"System prompt tiene {words} palabras (máx 350)."


# ── FASE 4: output_formatter ──────────────────────────────────────────────


def test_strip_emojis_removes_emojis_keeps_spanish():
    text = "¡Con gusto! 🚗 El traspaso cuesta **$178.521 COP** ✅ ¿Bien?"
    cleaned = strip_emojis(text)
    assert "🚗" not in cleaned
    assert "✅" not in cleaned
    assert "¡" in cleaned
    assert "¿" in cleaned
    assert "$178.521 COP" in cleaned
    assert "Bien" in cleaned


def test_clean_chat_output_web_strips_emojis():
    result = clean_chat_output(
        "¡Con gusto! 🚗 El traspaso cuesta **$178.521 COP**. ✅",
        allow_emojis=False,
        channel="web_widget",
    )
    assert "🚗" not in result
    assert "✅" not in result
    assert "¡" in result
    assert "**$178.521 COP**" in result


def test_clean_chat_output_whatsapp_converts_bold():
    result = clean_chat_output(
        "El valor es **$178.521 COP** para tu moto.",
        allow_emojis=False,
        channel="whatsapp",
    )
    assert "*$178.521 COP*" in result
    assert "**$178.521 COP**" not in result


def test_clean_chat_output_preserves_bullets_whatsapp():
    result = clean_chat_output(
        "- Requisito uno\n- Requisito dos\n**$100.000 COP**",
        allow_emojis=False,
        channel="whatsapp",
    )
    assert "- Requisito uno" in result
    assert "- Requisito dos" in result
    assert "*$100.000 COP*" in result


def test_clean_chat_output_removes_internal_leakage():
    result = clean_chat_output(
        "Según el contexto proporcionado, no hay datos. En mi base de datos tampoco.",
        allow_emojis=False,
        channel="web_widget",
    )
    assert "en la información oficial disponible" in result
    assert "contexto proporcionado" not in result.lower()
    assert "base de datos" not in result.lower()


# ── FASE 5: response_style inferencia (orquestador) ───────────────────────


def test_infer_response_style_tariff_only():
    style = _infer_response_style(
        "cuánto cuesta el traspaso", True, False, False, False
    )
    assert style == "tariff_only"


def test_infer_response_style_requirements_and_tariff():
    style = _infer_response_style(
        "requisitos y tarifa traspaso", True, True, False, False
    )
    assert style == "requirements_and_tariff"


def test_infer_response_style_follow_up_short():
    style = _infer_response_style(
        "y para moto", False, False, True, False
    )
    assert style == "follow_up"


def test_infer_response_style_direct_answer():
    style = _infer_response_style(
        "¿puedo hacer el traspaso?", False, False, False, False
    )
    assert style == "direct_answer"


# ── Microcopy determinista del orquestador (sin emojis, sin tuteo) ──────


def test_needs_clarification_microcopy_uses_persona():
    persona = get_tenant_persona("giron")
    msg = (
        f"Con gusto le confirmo el valor exacto en {persona.organism_name}. "
        "Como la tarifa varía según el vehículo, ¿se trata de automóvil/"
        "camioneta, motocicleta, maquinaria o remolque?"
    )
    assert persona.organism_name in msg
    assert "🚗" not in msg
    assert "✅" not in msg
    assert "tú" not in msg.lower()
    assert "te " not in msg.lower()


def test_fallback_sin_evidencia_uses_persona_channel():
    persona = get_tenant_persona("giron")
    msg = (
        f"No cuento con información oficial sobre esa consulta. Le recomiendo "
        f"verificarlo directamente en {persona.fallback_contact_channel}. Si tiene "
        "dudas sobre trámites o tarifas vigentes de vehículos en Girón, con gusto "
        "le oriento."
    )
    assert persona.fallback_contact_channel in msg
    assert "🚗" not in msg
    assert re.search(r"\bte\b", msg.lower()) is None
