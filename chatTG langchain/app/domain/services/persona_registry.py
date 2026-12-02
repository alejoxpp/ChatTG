"""Registro desacoplado de personalidades por organismo de tránsito.

Provee ``get_tenant_persona`` para recuperar el perfil configurado de un
tenant y ``build_style_directive`` para inyectar una guía de estilo corta
(2-4 líneas) según el estilo de respuesta y el tono emocional del turno,
sin saturar el system prompt de RAG_MODEL.
"""

from app.domain.models.persona import TenantPersonaConfig

_PERSONAS: dict[str, TenantPersonaConfig] = {
    "giron": TenantPersonaConfig(
        tenant_id="giron",
        organism_name="Secretaría de Tránsito de Girón",
        fallback_contact_channel=(
            "las ventanillas o canales oficiales de la Secretaría de Tránsito de Girón"
        ),
    ),
}


def get_tenant_persona(tenant_id: str) -> TenantPersonaConfig:
    """Retorna la personalidad configurada para el tenant, con fallback seguro.

    Args:
        tenant_id: Identificador del organismo de tránsito.

    Returns:
        TenantPersonaConfig: Perfil del tenant solicitado o un perfil genérico
            si no existe una entrada configurada.
    """
    persona = _PERSONAS.get(tenant_id)
    if persona is not None:
        return persona
    return TenantPersonaConfig(
        tenant_id=tenant_id,
        organism_name=f"Secretaría de Tránsito de {tenant_id.capitalize()}",
        fallback_contact_channel=(
            f"las ventanillas o canales oficiales de {tenant_id.capitalize()}"
        ),
    )


def build_style_directive(
    response_style: str,
    sentiment_tone: str,
    persona: TenantPersonaConfig,
    channel: str = "web_widget",
) -> str:
    """Construye una guía de estilo corta (2-4 líneas) para el turno actual.

    Combina la estructura según ``response_style``, la empatía según
    ``sentiment_tone`` y un cierre Next-Best-Action coherente, respetando
    el canal y los límites de personalidad del tenant.

    Args:
        response_style: Estilo de respuesta detectado
            (direct_answer, tariff_only, requirements_guide,
            requirements_and_tariff, follow_up).
        sentiment_tone: Tono emocional (neutral, empathy_loss, empathy_frustration).
        persona: Configuración de personalidad del tenant.
        channel: Canal de atención (web_widget o whatsapp).

    Returns:
        str: Bloque corto de directiva de estilo listo para inyectar en el prompt.
    """
    max_bullets = (
        persona.max_bullets_whatsapp if channel == "whatsapp" else persona.max_bullets_web
    )

    structure = _structure_directive(response_style, max_bullets)
    empathy = _empathy_directive(sentiment_tone)
    closing = _closing_directive(response_style)

    lines = [p for p in (structure, empathy, closing) if p]
    return " ".join(lines)


def _structure_directive(response_style: str, max_bullets: int) -> str:
    """Devuelve la directiva de estructura para el estilo de respuesta."""
    if response_style == "tariff_only":
        return (
            "Entrega el valor exacto en COP en negrita en la primera oración "
            "indicando la clase de vehículo; no agregues requisitos no solicitados; "
            "cierra ofreciendo brevemente los requisitos si el ciudadano los desea."
        )
    if response_style == "requirements_guide":
        return (
            f"Confirma el trámite en una oración y presenta una sola lista unificada "
            f"de máximo {max_bullets} viñetas con verbos de acción; cierra ofreciendo "
            f"consultar la tarifa si aplica."
        )
    if response_style == "requirements_and_tariff":
        return (
            f"Indica el valor exacto en COP en negrita en la primera oración y luego "
            f"resume los requisitos esenciales en máximo {max_bullets} viñetas cortas; "
            f"cierra con un siguiente paso útil."
        )
    if response_style == "follow_up":
        return (
            "Continúa directamente sin saludar de nuevo ni repetir lo ya explicado; "
            "entrega solo el dato nuevo solicitado y cierra con una sugerencia breve de avance."
        )
    # direct_answer (default)
    return (
        f"Responde la duda puntual con claridad en la primera oración; explica en "
        f"máximo {max_bullets} viñetas cortas las condiciones clave; cierra sugiriendo "
        f"un paso útil relacionado con el trámite."
    )


def _empathy_directive(sentiment_tone: str) -> str:
    """Devuelve la directiva de empatía según el tono emocional."""
    if sentiment_tone == "empathy_loss":
        return "Inicia con exactamente una frase breve y sobria de solidaridad antes de los pasos."
    if sentiment_tone == "empathy_frustration":
        return (
            "Inicia con exactamente una frase breve reconociendo la molestia de las "
            "gestiones previas y pasa de inmediato a los pasos claros."
        )
    return ""


def _closing_directive(response_style: str) -> str:
    """Devuelve la directiva de cierre Next-Best-Action, sin muletillas genéricas."""
    if response_style == "tariff_only":
        return "Cierra ofreciendo los requisitos del trámite si el ciudadano desea conocerlos."
    if response_style == "requirements_guide":
        return "Cierra ofreciendo consultar la tarifa oficial del trámite si aplica."
    if response_style == "requirements_and_tariff":
        return "Cierra indicando el siguiente paso concreto para iniciar el trámite."
    if response_style == "follow_up":
        return "Cierra sugiriendo el paso siguiente de avance del trámite."
    return (
        "Cierra sugiriendo el siguiente paso práctico del trámite; evita preguntas "
        "genéricas repetidas como ¿necesita aclarar algún otro detalle?."
    )
