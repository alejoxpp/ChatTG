"""Esquemas Pydantic para contratos HTTP, clasificación y contexto RAG.

Centraliza los modelos de entrada/salida y la salida estructurada del
clasificador rápido, garantizando validación y tipado estricto con Pydantic v2.
"""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.domain.entities.chat import ChatTurn, Chunk
from app.domain.models.persona import TenantPersonaConfig

TramiteKey = Literal[
    "traspaso",
    "matricula",
    "licencia_conduccion",
    "traslado_radicado",
    "cancelacion_matricula",
    "rematricula",
    "cambio_caracteristicas",
    "duplicado",
    "cambio_servicio",
    "alertas_gravamen",
    "cambio_placa",
    "general_runt",
]

_TRAMITE_ALIASES: dict[str, TramiteKey] = {
    "licencia": "licencia_conduccion",
    "cancelacion": "cancelacion_matricula",
    "prenda": "alertas_gravamen",
    "soat": "general_runt",
    "rtm": "general_runt",
    "multa": "general_runt",
    "tradicion": "general_runt",
}
_VALID_TRAMITE_KEYS: set[str] = {
    "traspaso",
    "matricula",
    "licencia_conduccion",
    "traslado_radicado",
    "cancelacion_matricula",
    "rematricula",
    "cambio_caracteristicas",
    "duplicado",
    "cambio_servicio",
    "alertas_gravamen",
    "cambio_placa",
    "general_runt",
}
VehicleClassKey = Literal["AUTO", "MOTO", "MAQ", "SEMI"]
ResponseStyle = Literal[
    "direct_answer",
    "tariff_only",
    "requirements_guide",
    "requirements_and_tariff",
    "follow_up",
]

_VEHICLE_CLASS_ALIASES: dict[str, VehicleClassKey] = {
    "auto": "AUTO",
    "automovil": "AUTO",
    "automóvil": "AUTO",
    "carro": "AUTO",
    "camioneta": "AUTO",
    "campero": "AUTO",
    "particular": "AUTO",
    "moto": "MOTO",
    "motocicleta": "MOTO",
    "maq": "MAQ",
    "maquinaria": "MAQ",
    "semi": "SEMI",
    "remolque": "SEMI",
    "semirremolque": "SEMI",
}


def normalize_vehicle_class_value(value: object) -> VehicleClassKey | None:
    """Normaliza sinónimos ciudadanos de vehículo a ``AUTO``, ``MOTO``, ``MAQ`` o ``SEMI``."""
    if value is None:
        return None
    cleaned = str(value).strip().lower()
    if not cleaned or cleaned in ("null", "none"):
        return None
    if cleaned.upper() in ("AUTO", "MOTO", "MAQ", "SEMI"):
        return cleaned.upper()  # type: ignore[return-value]
    for alias, normalized in _VEHICLE_CLASS_ALIASES.items():
        if alias in cleaned:
            return normalized
    return None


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
        topic_changed (bool): True si abre un tema o trámite nuevo sin relación
            con el historial o slots previos.
        asks_for_price (bool): True si pregunta explícitamente por tarifas o costos.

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
    tramite: TramiteKey | None = None
    slots: dict[str, str | None] = Field(default_factory=dict)
    rewritten_query: str = ""
    clarification_question: str = ""
    topic_changed: bool = Field(
        default=False,
        description=(
            "True si el mensaje actual abre un trámite o tema nuevo no relacionado "
            "con el historial o slots previos."
        ),
    )
    asks_for_price: bool = Field(
        default=False,
        description=(
            "True si el ciudadano pregunta explícitamente por tarifas, costos, "
            "precios o cuánto cuesta un trámite."
        ),
    )
    response_style: ResponseStyle = Field(
        default="direct_answer",
        description=(
            "Formato conversacional adecuado: 'direct_answer' para preguntas de sí/no o dudas "
            "normativas puntuales; 'tariff_only' si solo pregunta precio; 'requirements_guide' "
            "si pide requisitos/pasos completos de un trámite; 'follow_up' si continúa un turno "
            "previo."
        ),
    )
    asks_for_requirements: bool = Field(
        default=False,
        description=(
            "True si el ciudadano pregunta por requisitos, documentos, pasos o "
            "condiciones de un trámite."
        ),
    )
    tipo_vehiculo: VehicleClassKey | None = Field(
        default=None,
        description="Clase vehicular normalizada: AUTO, MOTO, MAQ, SEMI o null.",
    )
    external_jurisdictions: list[str] = Field(
        default_factory=list,
        description=(
            "Municipios o departamentos distintos al organismo activo mencionados "
            "por el ciudadano."
        ),
    )

    @field_validator("tipo_vehiculo", mode="before")
    @classmethod
    def normalize_tipo_vehiculo(cls, value: object) -> VehicleClassKey | None:
        """Normaliza sinónimos ciudadanos de vehículo a las 4 clases tarifarias."""
        return normalize_vehicle_class_value(value)

    @field_validator("tramite", mode="before")
    @classmethod
    def normalize_tramite(cls, value: object) -> str | None:
        """Normaliza sinónimos o variaciones menores a las 12 llaves oficiales."""
        if value is None:
            return None
        cleaned = str(value).strip().lower()
        if not cleaned or cleaned == "null":
            return None
        if cleaned in _VALID_TRAMITE_KEYS:
            return cleaned
        if cleaned in _TRAMITE_ALIASES:
            return _TRAMITE_ALIASES[cleaned]
        return "general_runt"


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
    pii_masked: bool = False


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
        style_hint (str): Guía dinámica de tono y estructura según el turno.
        asks_for_price (bool): Indica si el ciudadano consultó por costo o tarifa.
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)

    query: str
    tenant_id: str
    channel: str = "web_widget"
    slots: dict[str, str | None] = Field(default_factory=dict)
    chunks: list[Chunk]
    turns: tuple[ChatTurn, ...] = ()
    summary: str = ""
    style_hint: str = ""
    asks_for_price: bool = False
    response_style: ResponseStyle = "direct_answer"
    sentiment_tone: Literal["neutral", "empathy_loss", "empathy_frustration"] = "neutral"
    persona: TenantPersonaConfig | None = None
    style_directive: str | None = None
