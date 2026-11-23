"""Esquemas Pydantic para contratos HTTP, clasificación y contexto RAG.

Centraliza los modelos de entrada/salida y la salida estructurada del
clasificador rápido, garantizando validación y tipado estricto con Pydantic v2.
"""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.domain.entities.chat import ChatTurn, Chunk


class ChatRequest(BaseModel):
    """Solicitud ciudadana para el endpoint de mensajes de chat.

    Contrato de entrada para ``POST /api/v1/chat/messages``. El mensaje será
    sanitizado por la capa de seguridad antes de persistirse o enviarse a IA.

    Attributes:
        tenant_id (str): Identificador del organismo (ej. ``giron``,
            ``cundinamarca`` o ``nacional`` cuando aplique en datos).
        session_id (UUID): Identificador de sesión proporcionado por el cliente.
        channel (str): Canal de origen (web, whatsapp, api, etc.).
        message (str): Consulta en lenguaje natural del ciudadano.

    Example:
        >>> ChatRequest(
        ...     tenant_id="giron",
        ...     session_id=UUID("c6481b7b-4aeb-4edf-a82e-8d481d002f3b"),
        ...     channel="web",
        ...     message="¿Qué requisitos y tarifas para el traspaso de un vehículo en Girón?",
        ... )
    """

    model_config = ConfigDict(str_strip_whitespace=True)

    tenant_id: str = Field(min_length=1, max_length=80, pattern=r"^[a-z0-9_-]+$")
    session_id: UUID
    channel: str = Field(min_length=1, max_length=40)
    message: str = Field(min_length=1, max_length=8000)


class QueryClassification(BaseModel):
    """Salida estructurada del clasificador rápido (FAST_MODEL).

    Contiene la intención y señales de control necesarias para la orquestación
    determinista, sin incluir lógica de negocio dentro del modelo de lenguaje.

    Attributes:
        in_domain (bool): Indica si la consulta pertenece al dominio de tránsito.
        prompt_injection (bool): Señala intentos de manipulación o inyección.
        needs_clarification (bool): Indica si se requiere más información.
        tramite (str | None): Trámite detectado (ej. ``traspaso``).
        slots (dict[str, str | None]): Slots extraídos (ej. tipo de vehículo).
        rewritten_query (str): Consulta reescrita para mejorar recuperación.
        clarification_question (str): Pregunta sugerida cuando falta contexto.

    Example:
        >>> QueryClassification(
        ...     in_domain=True,
        ...     prompt_injection=False,
        ...     needs_clarification=False,
        ...     tramite="traspaso",
        ...     slots={"tipo_vehiculo": "automovil"},
        ... )
    """

    in_domain: bool
    prompt_injection: bool
    needs_clarification: bool
    tramite: str | None = None
    slots: dict[str, str | None] = Field(default_factory=dict)
    rewritten_query: str = ""
    clarification_question: str = ""


class ChatResponse(BaseModel):
    """Respuesta del servicio de chat con estado y trazabilidad.

    Estados válidos: ``ok``, ``needs_clarification``, ``blocked``, ``fallback``.

    Attributes:
        status (Literal["ok", "needs_clarification", "blocked", "fallback"]):
            Resultado de la orquestación.
        answer (str): Mensaje final para el ciudadano (sanitizado).
        session_id (UUID): Identificador de la sesión atendida.
        sources (list[str]): Fuentes documentales usadas en respuestas con
            grounding suficiente.

    Example:
        >>> ChatResponse(status="ok", answer="...", session_id=UUID("..."), sources=[])
    """

    status: Literal["ok", "needs_clarification", "blocked", "fallback"]
    answer: str
    session_id: UUID
    sources: list[str] = Field(default_factory=list)


class AnswerContext(BaseModel):
    """Contexto tipado entregado al generador RAG (RAG_MODEL).

    Agrupa evidencia y memoria necesaria para producir una respuesta
    estrictamente fundamentada en fuentes oficiales.

    Attributes:
        query (str): Consulta final a responder (sanitizada/reescrita).
        tenant_id (str): Sede para la cual se genera la respuesta.
        channel (str): Canal de atención ('web_widget' o 'whatsapp').
        slots (dict[str, str | None]): Datos detectados o extraídos del trámite.
        chunks: Fragmentos oficiales recuperados y filtrados.
        turns: Ventana reciente de conversación.
        summary (str): Resumen asíncrono previo de la sesión.
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)

    query: str
    tenant_id: str
    channel: str = "web_widget"
    slots: dict[str, str | None] = Field(default_factory=dict)
    chunks: list[Chunk]
    turns: tuple[ChatTurn, ...] = ()
    summary: str = ""
