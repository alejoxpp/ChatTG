"""Entidades inmutables del dominio para evidencia y memoria conversacional.

Define estructuras puras, independientes de frameworks, usadas por la capa de
aplicación para orquestar el flujo de chat sin acoplarse a detalles de
infraestructura.
"""

from dataclasses import dataclass, field
from typing import Literal


@dataclass(frozen=True, slots=True)
class Chunk:
    """Fragmento oficial recuperado desde la base documental híbrida.

    Representa una unidad de evidencia (norma, tarifa o preámbulo) con su
    metadato y similitud, usada para responder con grounding estricto.

    Attributes:
        chunk_id (int): Identificador único del fragmento en base de datos.
        tenant_id (str): Origen del fragmento (``nacional`` o sede local).
        content (str): Contenido en Markdown listo para contextualizar el RAG.
        source (str): Referencia documental legible para trazabilidad.
        chunk_type (Literal["texto_legal", "tabla_tarifa", "preambulo"]):
            Tipo semántico del fragmento.
        similarity (float): Similitud coseno calculada en la búsqueda vectorial.
        metadata (dict[str, str | int | None]): Metadatos adicionales
            (capítulo, artículo, trámite, etc.).
    """

    chunk_id: int
    tenant_id: str
    content: str
    source: str
    chunk_type: Literal["texto_legal", "tabla_tarifa", "preambulo"]
    similarity: float
    rrf_score: float = 0.0
    lexical_score: float = 0.0
    metadata: dict[str, str | int | None] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ChatTurn:
    """Mensaje individual sanitizado dentro de la ventana conversacional.

    Forma parte de la Capa 1 de memoria (ventana deslizante en PostgreSQL).

    Attributes:
        role (Literal["user", "assistant"]): Rol del emisor del mensaje.
        content (str): Contenido ya sanitizado para evitar exposición de PII.
    """

    role: Literal["user", "assistant"]
    content: str


@dataclass(frozen=True, slots=True)
class SessionMemory:
    """Estado consolidado de la memoria híbrida de una sesión.

    Integra las tres capas requeridas en Fase 1: ventana deslizante (turnos),
    slots estructurados y resumen asíncrono.

    Attributes:
        session_id (str): Identificador único de la sesión.
        tenant_id (str): Organismo de tránsito propietario de la sesión.
        turns (tuple[ChatTurn, ...]): Últimos mensajes sanitizados.
        extracted_slots (dict[str, str | None]): Slots estructurados (ej.
            ``{"tramite": "traspaso", "tipo_vehiculo": "automovil"}``).
        summary (str): Resumen asíncrono generado en segundo plano.

    Example:
        >>> SessionMemory("uuid", "giron", (), {"tramite": "traspaso"}, "")
    """

    session_id: str
    tenant_id: str
    turns: tuple[ChatTurn, ...] = ()
    extracted_slots: dict[str, str | None] = field(default_factory=dict)
    summary: str = ""
