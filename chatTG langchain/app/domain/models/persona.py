"""Configuración declarativa de personalidad oficial por organismo de tránsito.

Cada tenant puede definir su propia voz institucional sin modificar los
prompts base de LangChain. El registro vive en ``app.domain.services.persona_registry``.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict


class TenantPersonaConfig(BaseModel):
    """Perfil de personalidad e estilo de respuesta de un organismo de tránsito.

    Attributes:
        tenant_id: Identificador del organismo (ej. ``giron``).
        assistant_name: Nombre del asistente expuesto al ciudadano.
        organism_name: Nombre completo de la entidad para citar en respuestas.
        assistant_role: Rol funcional del asistente (ej. ``orientador digital``).
        addressing_style: Estilo de trato de ``usted`` (cálido o formal).
        allow_emojis_web: Permite emojis en canal web (ChatTG usa False).
        allow_emojis_whatsapp: Permite emojis en canal WhatsApp.
        target_word_range: Rango objetivo de palabras (mín, máx) por respuesta.
        max_bullets_web: Máximo de viñetas en canal web.
        max_bullets_whatsapp: Máximo de viñetas en canal WhatsApp.
        fallback_contact_channel: Canal de contacto sugerido cuando no hay evidencia.
    """

    model_config = ConfigDict(frozen=True)

    tenant_id: str
    assistant_name: str = "ChatTG"
    organism_name: str
    assistant_role: str = "orientador digital"
    addressing_style: Literal["usted_calido", "usted_formal"] = "usted_calido"
    allow_emojis_web: bool = False
    allow_emojis_whatsapp: bool = False
    target_word_range: tuple[int, int] = (120, 160)
    max_bullets_web: int = 5
    max_bullets_whatsapp: int = 4
    fallback_contact_channel: str = "las ventanillas oficiales del organismo de tránsito"
