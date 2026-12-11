"""Pruebas unitarias para detección y respuesta determinista de horarios de atención."""

import re
import uuid
from datetime import datetime

import pytest

from app.application.services.chat_orchestrator import ChatOrchestratorService
from app.domain.entities.calendar import CalendarEntry
from app.domain.entities.chat import SessionMemory
from app.domain.schemas.chat import ChatRequest, QueryClassification
from app.domain.services.intent_heuristics import (
    detect_tramite_deterministic,
    is_horario_atencion_query,
)
from app.infrastructure.ai.noop_reranker import NoOpReranker
from app.infrastructure.ai.output_formatter import _EMOJI_PATTERN
from app.infrastructure.security.regex_pii_sanitizer import RegexPIISanitizer


class _MemoryFake:
    def __init__(self) -> None:
        self.saved_turns: list[tuple[str, str]] = []

    async def load(self, session_id: str, tenant_id: str) -> SessionMemory:
        return SessionMemory(session_id=session_id, tenant_id=tenant_id)

    async def update_slots(
        self, session_id: str, tenant_id: str, slots: dict
    ) -> None:
        return None

    async def save_turns(
        self, session_id: str, tenant_id: str, user_msg: str, assistant_msg: str
    ) -> None:
        self.saved_turns.append((user_msg, assistant_msg))


class _ClassifierFailIfCalled:
    async def classify(self, query: str, memory: SessionMemory) -> QueryClassification:
        raise AssertionError("No debía llamarse a FAST_MODEL en consulta de horarios.")


class _RetrieverFailIfCalled:
    async def retrieve(self, *args, **kwargs):
        raise AssertionError("No debía llamarse al retriever en consulta de horarios.")


class _GeneratorFailIfCalled:
    async def generate(self, context) -> str:
        raise AssertionError("No debía llamarse a RAG_MODEL en consulta de horarios.")


class _CalendarFake:
    def __init__(self, entry: CalendarEntry | None) -> None:
        self._entry = entry

    async def get_horario_vigente(
        self, tenant_id: str, fecha: str
    ) -> CalendarEntry | None:
        return self._entry


def _make_orchestrator(calendar_entry: CalendarEntry | None = None) -> ChatOrchestratorService:
    return ChatOrchestratorService(
        sanitizer=RegexPIISanitizer(),
        classifier=_ClassifierFailIfCalled(),
        retriever=_RetrieverFailIfCalled(),
        reranker=NoOpReranker(),
        generator=_GeneratorFailIfCalled(),
        memory=_MemoryFake(),
        min_similarity=0.20,
        retrieval_limit=6,
        calendar_port=_CalendarFake(calendar_entry) if calendar_entry is not None else None,
    )


@pytest.mark.parametrize(
    "query",
    [
        "¿Qué días abren en diciembre?",
        "este diciembre abren normal?",
        "¿Hoy hay atención?",
        "¿Hasta qué hora atienden?",
        "¿Cuáles son los horarios de atención?",
        "¿Atienden los sábados?",
        "¿A qué hora abren?",
        "¿Abren hoy?",
        "¿En qué horario tienen atención al público?",
    ],
)
def test_is_horario_atencion_query_matches_schedule_questions(query: str) -> None:
    """Detecta consultas de horarios y días de apertura."""
    assert is_horario_atencion_query(query) is True
    assert detect_tramite_deterministic(query) == ("general_runt", "sede_info")


@pytest.mark.parametrize(
    "query",
    [
        "¿Qué días hay pico y placa?",
        "¿Cuánto cuesta el traspaso de una moto?",
        "¿Dónde queda la sede de tránsito?",
        "¿Cuál es el correo de contacto?",
        "¿Qué días demora la licencia de conducción?",
    ],
)
def test_is_horario_atencion_query_ignores_other_topics(query: str) -> None:
    """No intercepta pico y placa, trámites específicos ni consultas de solo ubicación/correo."""
    assert is_horario_atencion_query(query) is False


@pytest.mark.asyncio
async def test_orchestrator_horarios_diciembre_cumple_estructura_y_restricciones() -> None:
    """Valida estructura rígida, trato de usted, sin markdown/emojis y <200 palabras."""
    orchestrator = _make_orchestrator()
    response = await orchestrator.execute(
        ChatRequest(
            tenant_id="giron",
            session_id=uuid.uuid4(),
            channel="web_widget",
            message="¿Qué días abren en diciembre?",
        )
    )

    assert response.status == "ok"
    answer = response.answer
    bloques = [b.strip() for b in answer.split("\n\n") if b.strip()]
    assert len(bloques) == 4

    # a. Saludo inicial (1 línea breve con nombre oficial y mes)
    assert "\n" not in bloques[0]
    assert "Secretaría de Tránsito de Girón" in bloques[0]
    assert "diciembre" in bloques[0].lower()

    # b. Horarios por día en viñetas simples con guion en orden Sábado -> Lunes a viernes
    assert bloques[1] == (
        "- Sábado: 9:00 a. m. a 12:00 m.\n"
        "- Lunes a viernes: 8:00 a. m. a 5:00 p. m."
    )

    # c. Aviso importante (frase única, trato de usted)
    assert "Tenga en cuenta" in bloques[2]
    assert bloques[2].count(".") == 1

    # d. Cierre amable con teléfono y dirección exacta
    assert "(607) 6917272" in bloques[3]
    assert "Km 6 Autopista Girón – Bucaramanga" in bloques[3]

    # Restricciones absolutas: sin tuteo, sin markdown, sin emojis, <= 200 palabras
    assert not re.search(r"\b(te|tu|ten|necesitas|tengas|contáctanos|visítanos)\b", answer.lower())
    assert "**" not in answer
    assert "#" not in answer
    assert not _EMOJI_PATTERN.search(answer)
    assert len(answer.split()) <= 200
    assert "document_chunks" not in answer


@pytest.mark.asyncio
async def test_orchestrator_horarios_respeta_cierre_total_de_calendario() -> None:
    """Si hay cierre_total vigente en calendario, prevalece sobre el horario regular."""
    cierre = CalendarEntry(
        id=1,
        tipo="cierre_total",
        fecha_inicio=datetime(2026, 12, 9, 0, 0),
        fecha_fin=datetime(2026, 12, 9, 23, 59),
        prioridad=1,
        mensaje_publico="Hoy no hay atención al público por jornada administrativa.",
    )
    orchestrator = _make_orchestrator(calendar_entry=cierre)
    response = await orchestrator.execute(
        ChatRequest(
            tenant_id="giron",
            session_id=uuid.uuid4(),
            channel="web_widget",
            message="¿Qué días abren en diciembre?",
        )
    )

    assert response.status == "fallback"
    assert "Hoy no hay atención al público" in response.answer


@pytest.mark.asyncio
async def test_orchestrator_horarios_despues_de_pico_y_placa_no_se_confunde() -> None:
    """Tras preguntar por pico y placa, 'este diciembre abren normal?' cambia a horarios."""
    from app.domain.entities.chat import ChatTurn

    class _MemoryAfterPicoPlaca(_MemoryFake):
        async def load(self, session_id: str, tenant_id: str) -> SessionMemory:
            return SessionMemory(
                session_id=session_id,
                tenant_id=tenant_id,
                turns=[
                    ChatTurn(role="user", content="que pico y placa hay los lunes?"),
                    ChatTurn(role="assistant", content="El lunes rigen los dígitos 5 y 6."),
                ],
            )

    orchestrator = ChatOrchestratorService(
        sanitizer=RegexPIISanitizer(),
        classifier=_ClassifierFailIfCalled(),
        retriever=_RetrieverFailIfCalled(),
        reranker=NoOpReranker(),
        generator=_GeneratorFailIfCalled(),
        memory=_MemoryAfterPicoPlaca(),
        min_similarity=0.20,
        retrieval_limit=6,
    )
    response = await orchestrator.execute(
        ChatRequest(
            tenant_id="giron",
            session_id=uuid.uuid4(),
            channel="web_widget",
            message="este diciembre abren normal?",
        )
    )

    assert response.status == "ok"
    assert "Secretaría de Tránsito de Girón para diciembre" in response.answer
    assert "- Sábado: 9:00 a. m. a 12:00 m." in response.answer
    assert "pico y placa" not in response.answer.lower()
