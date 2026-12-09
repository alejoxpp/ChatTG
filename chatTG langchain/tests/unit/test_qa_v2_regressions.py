"""Pruebas unitarias de regresión para la auditoría QA v2 (23 escenarios)."""

import uuid
from typing import Any

import pytest

from app.application.services.chat_orchestrator import ChatOrchestratorService
from app.domain.entities.chat import ChatTurn, Chunk, SessionMemory
from app.domain.schemas.chat import AnswerContext, ChatRequest, QueryClassification
from app.domain.services.intent_heuristics import (
    detect_tramite_deterministic,
    detect_uncovered_followup,
    detect_user_sentiment_tone,
    is_short_vehicle_followup,
)
from app.domain.services.jurisdiction_guard import (
    detect_vehicle_class_deterministic,
    has_price_intent_keywords,
)
from app.infrastructure.ai import langchain_rag
from app.infrastructure.ai.noop_reranker import NoOpReranker
from app.infrastructure.ai.output_formatter import (
    clean_chat_output,
    extract_fallback_signal,
)
from app.infrastructure.security.regex_pii_sanitizer import RegexPIISanitizer


class _MemoryFake:
    def __init__(self) -> None:
        self.slots: dict[str, Any] = {}
        self.turns: list[ChatTurn] = []

    async def load(self, session_id: str, tenant_id: str) -> SessionMemory:
        return SessionMemory(
            session_id=session_id,
            tenant_id=tenant_id,
            turns=list(self.turns[-6:]),
            extracted_slots=dict(self.slots),
            summary="",
        )

    async def save_turns(
        self,
        session_id: str,
        tenant_id: str,
        user_msg: str,
        assistant_msg: str,
    ) -> None:
        self.turns.append(ChatTurn(role="user", content=user_msg))
        self.turns.append(ChatTurn(role="assistant", content=assistant_msg))

    async def update_slots(
        self, session_id: str, tenant_id: str, slots: dict[str, Any]
    ) -> None:
        self.slots.update(slots)

    async def update_summary(
        self, session_id: str, tenant_id: str, summary: str
    ) -> None:
        return None


class _SequenceClassifier:
    def __init__(self, responses: list[QueryClassification]) -> None:
        self._responses = list(responses)

    async def classify(
        self, query: str, memory: SessionMemory
    ) -> QueryClassification:
        return self._responses.pop(0)


class _RetrieverSpy:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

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
        self.calls.append(
            {
                "tenant_id": tenant_id,
                "query": query,
                "tramite": tramite,
                "limit": limit,
                "include_tariffs": include_tariffs,
                "prioritize_tariffs": prioritize_tariffs,
                "vehicle_class": vehicle_class,
                "sub_intent": sub_intent,
            }
        )
        return [
            Chunk(
                chunk_id=775,
                tenant_id="giron",
                content=(
                    "| Traslado de Cuenta | Automóvil, camioneta o campero (AUTO) | "
                    "$278.824 COP |"
                ),
                source="Tarifario Oficial de Tránsito de Girón",
                chunk_type="tabla_tarifa",
                similarity=0.92,
            )
        ]


class _GeneratorSpy:
    def __init__(self) -> None:
        self.contexts: list[AnswerContext] = []

    async def generate(self, context: AnswerContext) -> str:
        self.contexts.append(context)
        return "El traslado de cuenta para automóvil/camioneta cuesta $278.824 COP."


@pytest.mark.asyncio
async def test_mt01_short_vehicle_followup_preserves_tramite_and_price() -> None:
    """MT-01: 'Es una camioneta' hereda traslado_radicado aunque FAST_MODEL falle."""
    memory = _MemoryFake()
    retriever = _RetrieverSpy()
    generator = _GeneratorSpy()
    classifier = _SequenceClassifier(
        [
            QueryClassification(
                in_domain=True,
                prompt_injection=False,
                needs_clarification=False,
                tramite="traslado_radicado",
                asks_for_price=True,
                asks_for_requirements=False,
                rewritten_query="trasladar cuenta vehiculo Giron",
            ),
            QueryClassification(
                in_domain=True,
                prompt_injection=False,
                needs_clarification=False,
                topic_changed=True,
                tramite="cambio_caracteristicas",
                tipo_vehiculo="AUTO",
                asks_for_price=False,
                rewritten_query="camioneta cambio caracteristicas",
            ),
        ]
    )
    orchestrator = ChatOrchestratorService(
        sanitizer=RegexPIISanitizer(),
        memory=memory,
        classifier=classifier,
        retriever=retriever,
        reranker=NoOpReranker(),
        generator=generator,
        min_similarity=0.20,
        retrieval_limit=4,
    )
    sid = uuid.uuid4()

    resp1 = await orchestrator.execute(
        ChatRequest(
            tenant_id="giron",
            session_id=sid,
            channel="web_widget",
            message="¿Cuánto vale trasladar la cuenta de mi vehículo desde Girón?",
        )
    )
    assert resp1.status == "needs_clarification"
    assert memory.slots["tramite"] == "traslado_radicado"
    assert memory.slots["asks_for_price"] == "True"

    resp2 = await orchestrator.execute(
        ChatRequest(
            tenant_id="giron",
            session_id=sid,
            channel="web_widget",
            message="Es una camioneta",
        )
    )
    assert resp2.status == "ok"
    assert len(retriever.calls) == 1
    call = retriever.calls[0]
    assert call["tramite"] == "traslado_radicado"
    assert call["include_tariffs"] is True
    assert call["prioritize_tariffs"] is True
    assert call["vehicle_class"] == "AUTO"
    assert generator.contexts[0].response_style == "follow_up"


def test_mt02_topic_change_is_not_treated_as_short_followup() -> None:
    """MT-02: Un cambio explícito de tema no se confunde con seguimiento corto."""
    msg = "Cambiando de tema, ¿cómo saco el duplicado de mi licencia de conducción por pérdida?"
    assert is_short_vehicle_followup(msg) is False


def test_deterministic_heuristics_for_c01_c03_n05_and_c02() -> None:
    """Valida detección determinista en lenguaje coloquial y tono emocional."""
    c01_msg = (
        "compre una moto de segunda y quiero ponerla a mi nombre, "
        "q papeles necesito y cuanto sale en giron?"
    )
    assert detect_tramite_deterministic(c01_msg) == ("traspaso", "ordinario")
    assert detect_vehicle_class_deterministic(c01_msg) == "MOTO"
    assert has_price_intent_keywords(c01_msg) is True

    c03_msg = (
        "Mi esposa falleció el mes pasado y el carro estaba a nombre de ella, "
        "¿qué debemos hacer para pasarlo a nombre de los hijos?"
    )
    assert detect_tramite_deterministic(c03_msg) == ("traspaso", "sucesion")
    assert detect_user_sentiment_tone(c03_msg) == "empathy_loss"

    n05_msg = "Voy a pasar mi carro de gasolina a gas natural"
    assert detect_tramite_deterministic(n05_msg) == ("cambio_caracteristicas", "combustible")

    c02_msg = "Qué rabia, ya fui dos veces y nadie me dice claro cómo levantar la prenda"
    assert detect_tramite_deterministic(c02_msg) == ("alertas_gravamen", "levantamiento")
    assert detect_user_sentiment_tone(c02_msg) == "empathy_frustration"


def test_extract_fallback_signal_distinguishes_no_evidence_from_mixed_answers() -> None:
    """J-03/J-04 caen en fallback; N-09 y J-02 con evidencia parcial siguen en ok."""
    _, is_fb_j03 = extract_fallback_signal(
        "No puedo proporcionar información sobre el pico y placa en Girón."
    )
    assert is_fb_j03 is True

    _, is_fb_j04 = extract_fallback_signal(
        "Lo siento, pero no tengo información sobre un curso pedagógico. "
        "Fuente: No se proporciona una fuente específica."
    )
    assert is_fb_j04 is True

    _, is_fb_n09 = extract_fallback_signal(
        "El valor del certificado de tradición es de $89.776 COP. "
        "No encontré información específica sobre la licencia C1."
    )
    assert is_fb_n09 is False

    _, is_fb_j02 = extract_fallback_signal(
        "No tengo la información sobre el costo en Bogotá. Sin embargo, los "
        "requisitos según la Resolución 20233040017145 son los siguientes."
    )
    assert is_fb_j02 is False


def test_clean_chat_output_fixes_tuteo_meta_leaks_and_glossary() -> None:
    """Corrige tuteo, fugas meta y deformaciones de vocabulario del modelo 8B."""
    raw = (
        "Sí, puedes cambiar el color de tu carro. Verifica que tengas SOAT y "
        "no esté salvado por concepto de multas. No encontré datos en el contexto "
        "proporcionado. Presenta imagen de las impresiones y certificado individual "
        "de duana.\nFuente: No se proporciona una fuente específica.\n"
        "¿Hay algo más en lo que pueda ayudarte?"
    )
    cleaned = clean_chat_output(raw)
    assert "puede cambiar" in cleaned
    assert "su carro" in cleaned
    assert "Verifique que tenga SOAT" in cleaned
    assert "esté a paz y salvo por concepto de multas" in cleaned
    assert "en la información oficial cargada" in cleaned
    assert "en el contexto proporcionado" not in cleaned
    assert "imagen de las improntas" in cleaned
    assert "certificado individual de aduana" in cleaned
    assert "Fuente: No se proporciona" not in cleaned
    assert "pueda ayudarle" in cleaned


def test_direct_answer_guide_prevents_contradictory_yes_openings() -> None:
    """La guía direct_answer prohíbe abrir con 'Sí' si hay condición bloqueante."""
    guide = langchain_rag._RESPONSE_STYLE_GUIDES["direct_answer"]
    assert "('Sí...', 'No...'" not in guide
    assert "aclara que debe cumplirse antes del trámite" in guide


def test_uncovered_followup_preserves_multas_context() -> None:
    """Seguimientos cortos tras multas mantienen el cortocircuito sin ir a RAG."""
    last = "como puedo pagar una multa de una moto"
    assert detect_uncovered_followup("donde puedo conseguir info", last) == "multas_comparendos"
    assert (
        detect_uncovered_followup("y cuanto cuesta el traspaso de una moto?", last)
        is None
    )


def test_color_change_maps_deterministically_to_cambio_caracteristicas() -> None:
    """'necesito cambiar el color de mi moto' mapea a cambio_caracteristicas/color."""
    assert detect_tramite_deterministic("necesito cambiar el color de mi moto") == (
        "cambio_caracteristicas",
        "color",
    )


def test_sede_info_and_official_contacts_preserved() -> None:
    """Consultas de horario/dirección van a general_runt y teléfonos oficiales no se ocultan."""
    from app.domain.services.intent_heuristics import detect_uncovered_transit_topic

    assert detect_tramite_deterministic("¿Cuál es el horario de atención?") == (
        "general_runt",
        "sede_info",
    )
    assert detect_tramite_deterministic("¿Dónde queda la sede de tránsito?") == (
        "general_runt",
        "sede_info",
    )
    assert detect_uncovered_transit_topic("¿Cuál es el horario de atención?") is None
    assert detect_uncovered_transit_topic("¿mañana hay pico y placa?") == "pico_y_placa"

    sanitizer = RegexPIISanitizer()
    text = (
        "Teléfonos: (607) 6917272 y (310) 2445169. Correo: info@transitodegiron.com.co. "
        "Ciudadano: 3001234567, cédula 12345678, juan@gmail.com."
    )
    sanitized = sanitizer.sanitize(text)
    assert "(310) 2445169" in sanitized
    assert "6917272" in sanitized
    assert "info@transitodegiron.com.co" in sanitized
    assert "3001234567" not in sanitized
    assert "12345678" not in sanitized
    assert "juan@gmail.com" not in sanitized
