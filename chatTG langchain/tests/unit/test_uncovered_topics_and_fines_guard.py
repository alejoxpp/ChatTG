"""Pruebas unitarias para temas de tránsito sin cobertura documental y
guardia contra falsos VERIFICADOS.

Valida:
- detect_uncovered_transit_topic para multas/comparendos, pico y placa,
  patios/grúas (detección por raíz temática).
- has_price_intent_keywords no dispara con "pagar una multa" ni similares.
- Cortocircuito del orquestador ANTES de FAST_MODEL: fallback sin invocar
  clasificador, retriever ni generator para temas sin cobertura (< 1 s).
- No-regresión N-01: trámites cubiertos que mencionan multas/SIMIT siguen al
  flujo RAG.
- Reemplazo de texto alucinado de RAG_MODEL cuando is_fallback=True.
- Limpieza de tuteo residual en output_formatter.
"""

import time
import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest

from app.application.services.chat_orchestrator import ChatOrchestratorService
from app.domain.entities.chat import Chunk, SessionMemory
from app.domain.entities.pico_placa import PicoPlacaEntry
from app.domain.schemas.chat import ChatRequest, QueryClassification
from app.domain.services.intent_heuristics import detect_uncovered_transit_topic
from app.domain.services.jurisdiction_guard import has_price_intent_keywords
from app.infrastructure.ai.noop_reranker import NoOpReranker
from app.infrastructure.ai.output_formatter import clean_chat_output
from app.infrastructure.security.regex_pii_sanitizer import RegexPIISanitizer


class _RetrieverSpy:
    """Registra si se llamó a retrieve; devuelve chunks vacíos por defecto."""

    def __init__(self) -> None:
        self.called = False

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
        self.called = True
        return []


class _GeneratorSpy:
    """Registra si se llamó a generate y devuelve un texto fijo."""

    def __init__(self, text: str = "") -> None:
        self.called = False
        self.text = text

    async def generate(self, context) -> str:
        self.called = True
        return self.text


class _ClassifierFixed:
    """Clasificador que devuelve una clasificación fija."""

    def __init__(self, classification: QueryClassification) -> None:
        self._classification = classification

    async def classify(self, query: str, memory: SessionMemory) -> QueryClassification:
        return self._classification


class _MemoryFake:
    """Memoria falsa sin turnos ni slots."""

    def __init__(self) -> None:
        self.saved = False

    async def load(self, session_id: str, tenant_id: str) -> SessionMemory:
        return SessionMemory(session_id=session_id, tenant_id=tenant_id)

    async def update_slots(
        self, session_id: str, tenant_id: str, slots: dict
    ) -> None:
        return None

    async def save_turns(
        self, session_id: str, tenant_id: str, user_msg: str, assistant_msg: str
    ) -> None:
        self.saved = True


class _PromptGuardAllow:
    """Prompt guard que nunca bloquea."""

    class _Result:
        is_injection = False
        rule_id = ""

    def inspect(self, text: str) -> _Result:
        return self._Result()


class _PicoPlacaFake:
    """Puerto de pico y placa que devuelve reglas predefinidas."""

    def __init__(self, reglas: list[PicoPlacaEntry]) -> None:
        self._reglas = reglas

    async def listar(
        self,
        fecha: str | None = None,
        tipo_vehiculo: str | None = None,
        activo: bool | None = None,
    ) -> list[PicoPlacaEntry]:
        return list(self._reglas)

    async def get_vigente(
        self, fecha: str, tipo_vehiculo: str
    ) -> PicoPlacaEntry | None:
        return None

    async def crear(
        self, entrada: PicoPlacaEntry, usuario_id: int
    ) -> PicoPlacaEntry:
        return entrada

    async def actualizar(
        self, regla_id: int, datos: dict, usuario_id: int
    ) -> PicoPlacaEntry | None:
        return None

    async def eliminar(self, regla_id: int, usuario_id: int, hard: bool = False) -> bool:
        return True


def _make_service(
    classifier: QueryClassification,
    retriever: _RetrieverSpy | None = None,
    generator: _GeneratorSpy | None = None,
    pico_placa_port: _PicoPlacaFake | None = None,
) -> ChatOrchestratorService:
    """Construye un orquestador con dependencias inyectadas para pruebas."""
    return ChatOrchestratorService(
        sanitizer=RegexPIISanitizer(),
        classifier=_ClassifierFixed(classifier),
        retriever=retriever or _RetrieverSpy(),
        reranker=NoOpReranker(),
        generator=generator or _GeneratorSpy(),
        memory=_MemoryFake(),
        min_similarity=0.20,
        retrieval_limit=6,
        prompt_guard=_PromptGuardAllow(),
        pico_placa_port=pico_placa_port,
    )


# ── Tarea 1: detect_uncovered_transit_topic ──────────────────────────────


@pytest.mark.parametrize(
    "text,expected",
    [
        ("necesito pagar una multa, como lo hago", "multas_comparendos"),
        ("pagar comparendo de tránsito", "multas_comparendos"),
        ("cómo pago una multa de tránsito", "multas_comparendos"),
        ("curso pedagógico para descuento del 50", "multas_comparendos"),
        ("impugnar un comparendo", "multas_comparendos"),
        ("acuerdo de pago de multas", "multas_comparendos"),
        ("consultar estado simit de una multa", "multas_comparendos"),
        ("¿mañana hay pico y placa en Girón?", "pico_y_placa"),
        ("horario de atención los sábados", None),
        ("teléfono de la secretaría de tránsito", None),
        ("me inmovilizaron la moto, ¿cómo la saco de patios?", "patios_gruas"),
        ("tarifa de patios y grúas", "patios_gruas"),
        # Trámites cubiertos -> None (blinda N-01).
        ("traspaso de mi carro con multa pendiente en SIMIT", None),
        ("¿puedo renovar mi licencia si tengo un comparendo?", None),
        ("requisitos para matrícula inicial", None),
        ("cuánto cuesta el traspaso de una moto", None),
        ("saludo inicial", None),
    ],
)
def test_detect_uncovered_transit_topic(text, expected):
    assert detect_uncovered_transit_topic(text) == expected


# ── Tarea 2: has_price_intent_keywords no dispara con "pagar multa" ──────


@pytest.mark.parametrize(
    "text",
    [
        "necesito pagar una multa, como lo hago",
        "pagar comparendo de tránsito",
        "pago de comparendos",
        "acuerdo de pago de multas",
        "solo quiero pagar",
    ],
)
def test_has_price_intent_keywords_excludes_fines(text):
    assert has_price_intent_keywords(text) is False


@pytest.mark.parametrize(
    "text",
    [
        "¿cuánto cuesta el traspaso de una moto?",
        "cuál es el valor de la matrícula",
        "precio de duplicado de licencia",
        "tarifas de tránsito Girón",
        "cuánto sale el traslado de cuenta",
    ],
)
def test_has_price_intent_keywords_includes_real_tariff(text):
    assert has_price_intent_keywords(text) is True


# ── Tarea 1/2: Variantes naturales de multas (sin FAST_MODEL/retrieve/generate) ─


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "message",
    [
        "como puedo pagar mi multa",
        "donde pago un comparendo en giron",
        "tengo una fotomulta, que hago?",
        "como hago un acuerdo de pago por infracciones",
    ],
)
async def test_orchestrator_multas_variantes_sin_rag(message):
    """Variantes de multas/comparendos: fallback inmediato, sin llamar a FAST_MODEL ni RAG."""
    classifier_mock = AsyncMock()
    classifier_mock.classify = AsyncMock(
        return_value=QueryClassification(
            in_domain=True,
            prompt_injection=False,
            needs_clarification=False,
            tramite=None,
            asks_for_price=False,
            asks_for_requirements=False,
            rewritten_query=message,
        )
    )
    retriever = _RetrieverSpy()
    generator = _GeneratorSpy()
    service = _make_service(
        classifier_mock.classify,  # type: ignore[arg-type]
        retriever=retriever,
        generator=generator,
    )

    start = time.perf_counter()
    response = await service.execute(
        ChatRequest(
            tenant_id="giron",
            session_id=uuid.uuid4(),
            channel="web_widget",
            message=message,
        )
    )
    elapsed = time.perf_counter() - start

    assert response.status == "fallback"
    assert response.sources == []
    assert retriever.called is False
    assert generator.called is False
    # FAST_MODEL no debe haberse invocado (cortocircuito antes de classify).
    classifier_mock.classify.assert_not_called()
    assert elapsed < 1.0, f"Debe responder en <1s, tardó {elapsed:.2f}s"
    assert "$88.412" not in response.answer
    assert "aduana" not in response.answer.lower()
    assert "matrícula inicial" not in response.answer.lower()
    assert "🚗" not in response.answer
    assert "✅" not in response.answer


# ── Tarea 2: Cortocircuito pico y placa y patios/grúas (sin RAG) ────────


@pytest.mark.asyncio
async def test_orchestrator_pico_y_placa_fallback():
    retriever = _RetrieverSpy()
    generator = _GeneratorSpy()
    service = _make_service(
        QueryClassification(
            in_domain=True,
            prompt_injection=False,
            needs_clarification=False,
            tramite=None,
            asks_for_price=False,
            asks_for_requirements=False,
            rewritten_query="pico y placa",
        ),
        retriever=retriever,
        generator=generator,
    )

    response = await service.execute(
        ChatRequest(
            tenant_id="giron",
            session_id=uuid.uuid4(),
            channel="web_widget",
            message="¿Cuál es el pico y placa en Girón?",
        )
    )

    assert response.status == "fallback"
    assert response.sources == []
    assert retriever.called is False
    assert generator.called is False


@pytest.mark.asyncio
async def test_orchestrator_pico_y_placa_responde_con_datos():
    """Con reglas cargadas, el chat responde pico y placa desde la tabla (ok)."""
    reglas = [
        PicoPlacaEntry(
            id=1,
            fecha=datetime(2026, 10, 5, tzinfo=UTC),
            digitos="5 y 6",
            tipo_vehiculo="todos",
            regla_oficial="Lunes: no circulan placas terminadas en 5 o 6.",
        ),
        PicoPlacaEntry(
            id=2,
            fecha=datetime(2026, 10, 6, tzinfo=UTC),
            digitos="7 y 8",
            tipo_vehiculo="todos",
            regla_oficial="Martes: no circulan placas terminadas en 7 u 8.",
        ),
    ]
    retriever = _RetrieverSpy()
    generator = _GeneratorSpy()
    service = _make_service(
        QueryClassification(
            in_domain=True,
            prompt_injection=False,
            needs_clarification=False,
            tramite=None,
            asks_for_price=False,
            asks_for_requirements=False,
            rewritten_query="pico y placa",
        ),
        retriever=retriever,
        generator=generator,
        pico_placa_port=_PicoPlacaFake(reglas),
    )

    response = await service.execute(
        ChatRequest(
            tenant_id="giron",
            session_id=uuid.uuid4(),
            channel="web_widget",
            message="¿Cuál es el pico y placa en Girón?",
        )
    )

    assert response.status == "ok"
    assert "5 y 6" in response.answer
    assert "Lunes" in response.answer
    assert retriever.called is False
    assert generator.called is False
    retriever = _RetrieverSpy()
    generator = _GeneratorSpy()
    service = _make_service(
        QueryClassification(
            in_domain=True,
            prompt_injection=False,
            needs_clarification=False,
            tramite=None,
            asks_for_price=False,
            asks_for_requirements=False,
            rewritten_query="inmovilizaron moto patios",
        ),
        retriever=retriever,
        generator=generator,
    )

    response = await service.execute(
        ChatRequest(
            tenant_id="giron",
            session_id=uuid.uuid4(),
            channel="web_widget",
            message="Me inmovilizaron la moto, ¿cómo la saco de patios?",
        )
    )

    assert response.status == "fallback"
    assert response.sources == []
    assert retriever.called is False
    assert generator.called is False


# ── Tarea 3: No-regresión N-01 (trámites cubiertos con multa/SIMIT) ───


@pytest.mark.asyncio
async def test_orchestrator_traspaso_con_multa_simit_continua_rag():
    """N-01: trámite cubierto que menciona multa/SIMIT no debe cortocircuitar."""
    retriever = _RetrieverSpy()
    generator = _GeneratorSpy("Respuesta de traspaso con evidencia.")
    service = _make_service(
        QueryClassification(
            in_domain=True,
            prompt_injection=False,
            needs_clarification=False,
            tramite="traspaso",
            asks_for_price=False,
            asks_for_requirements=False,
            tipo_vehiculo="AUTO",
            rewritten_query="traspaso carro comprador multa SIMIT",
        ),
        retriever=retriever,
        generator=generator,
    )

    await service.execute(
        ChatRequest(
            tenant_id="giron",
            session_id=uuid.uuid4(),
            channel="web_widget",
            message=(
                "¿Puedo hacer el traspaso de mi carro si el comprador tiene "
                "una multa pendiente en el SIMIT?"
            ),
        )
    )

    # Debe continuar al flujo RAG (no cortocircuito por tema sin cobertura).
    assert retriever.called is True or generator.called is True


@pytest.mark.asyncio
async def test_orchestrator_comparendo_renovar_licencia_continua_rag():
    """N-01: comparendo + renovar licencia no debe cortocircuitar."""
    retriever = _RetrieverSpy()
    generator = _GeneratorSpy("Respuesta de licencia.")
    service = _make_service(
        QueryClassification(
            in_domain=True,
            prompt_injection=False,
            needs_clarification=False,
            tramite="licencia_conduccion",
            asks_for_price=False,
            asks_for_requirements=True,
            rewritten_query="renovar licencia con comparendo",
        ),
        retriever=retriever,
        generator=generator,
    )

    await service.execute(
        ChatRequest(
            tenant_id="giron",
            session_id=uuid.uuid4(),
            channel="web_widget",
            message="¿Si tengo un comparendo puedo renovar mi licencia de conducción?",
        )
    )

    assert retriever.called is True or generator.called is True


# ── Tarea 4: Reemplazo de texto alucinado cuando RAG_MODEL is_fallback=True ─


@pytest.mark.asyncio
async def test_orchestrator_rag_alucinado_reemplazado_por_fallback():
    """Si RAG_MODEL devuelve texto alucinado con is_fallback=True, se descarta
    y se usa el mensaje determinista de fallback sin fuentes."""
    alucinado = (
        "Lo siento, pero no tengo información sobre la tarifa oficial...\n"
        "Requisitos para pagar una multa:\n"
        "- Debe presentar la factura electrónica de venta\n"
        "- Certificado individual de aduana\n"
        "- Declaración de importación\n"
        "- Preasignar una placa\n"
        "- CEPD"
    )

    # Retriever que devuelve chunks para que el flujo llegue al generador.
    class _RetrieverWithChunks:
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
            return [
                Chunk(
                    chunk_id=1,
                    tenant_id="nacional",
                    content="Artículo 5.3.2.1 Traspaso ordinario.",
                    source="Resolución 20233040017145 de 2023",
                    chunk_type="texto_legal",
                    similarity=0.5,
                )
            ]

    # Clasificador con trámite cubierto (traspaso) para que el cortocircuito
    # de tema sin cobertura retorne None y el flujo llegue a RAG_MODEL.
    generator = _GeneratorSpy(alucinado)
    service = _make_service(
        QueryClassification(
            in_domain=True,
            prompt_injection=False,
            needs_clarification=False,
            tramite="traspaso",
            asks_for_price=False,
            asks_for_requirements=False,
            tipo_vehiculo="AUTO",
            rewritten_query="requisitos traspaso vehículo",
        ),
        retriever=_RetrieverWithChunks(),
        generator=generator,
    )

    response = await service.execute(
        ChatRequest(
            tenant_id="giron",
            session_id=uuid.uuid4(),
            channel="web_widget",
            message="requisitos para traspaso de vehículo",
        )
    )

    # El generador sí se invocó (trámite cubierto, no cortocircuito), pero su
    # respuesta alucinada fue reemplazada por el fallback determinista.
    assert generator.called is True
    assert response.status == "fallback"
    assert response.sources == []
    assert "aduana" not in response.answer.lower()
    assert "factura electrónica" not in response.answer.lower()
    assert "CEPD" not in response.answer
    assert "matrícula inicial" not in response.answer.lower()
    assert "🚗" not in response.answer
    assert "✅" not in response.answer


# ── Tarea 5: Limpieza de tuteo residual ──────────────────────────────────


def test_clean_chat_output_tuteo_residual():
    result = clean_chat_output(
        "Paga la multa en el sistema. Asegúrate de llevar el recibo. "
        "Consulta los requisitos. Revisa el formulario.",
        channel="web_widget",
    )
    assert "Pague la multa en el sistema." in result
    assert "Asegúrese de llevar el recibo." in result
    assert "Consulte los requisitos." in result
    assert "Revise el formulario." in result
    assert "Paga la" not in result
    assert "Asegúrate" not in result
