"""Perfil de voz multi-tenant y señales conversacionales deterministas.

Centraliza la identidad de tono por organismo (``tenant_id``) y la detección
ligera de contexto sensible, continuidad de turno y forma óptima de respuesta,
sin agregar llamadas adicionales al modelo de lenguaje.
"""

import re
from dataclasses import dataclass
from typing import Literal

SensitiveContext = Literal["sucesion", "hurto", "error_entidad"]
AnswerShape = Literal["precio_unico", "si_no", "requisitos_agrupados", "mixto"]

_SUCESION_PATTERN = re.compile(
    r"\b(falleci[oó]|muri[oó]|difunt[oa]|herencia|sucesi[oó]n|adjudicaci[oó]n)\b",
    re.IGNORECASE,
)
_HURTO_PATTERN = re.compile(
    r"\b(robaron|hurto|robo|hurtad[oa])\b",
    re.IGNORECASE,
)
_ERROR_ENTIDAD_PATTERN = re.compile(
    r"\b(error\s+de\s+digitaci[oó]n|qued[oó]\s+mal\s+escrit[oa]|mal\s+digitad[oa]|revocatoria)\b",
    re.IGNORECASE,
)
_YES_NO_PATTERN = re.compile(
    r"^\s*(?:¿\s*)?(?:puedo|se\s+puede|aplica|es\s+necesario|necesito|requiero|debo)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class TenantVoiceProfile:
    """Configuración de voz institucional y mensajes de control por organismo.

    Attributes:
        tenant_id (str): Identificador del organismo de tránsito.
        display_name (str): Nombre legible para mostrar al ciudadano.
        blocked_injection_msg (str): Mensaje en trato de ``usted`` para Barrera 1.
        blocked_classifier_msg (str): Mensaje para bloqueo de seguridad del clasificador.
        out_of_domain_msg (str): Respuesta orientativa cuando la consulta es ajena.
        m01_vehicle_clarification_msg (str): Pregunta de aclaración vehicular.
        clarification_default_msg (str): Pregunta por defecto cuando falta el trámite.
        no_evidence_msg (str): Fallback honesto con salida útil cuando no hay chunks.
        generator_error_msg (str): Fallback si falla la generación del modelo RAG.
    """

    tenant_id: str
    display_name: str
    blocked_injection_msg: str
    blocked_classifier_msg: str
    out_of_domain_msg: str
    m01_vehicle_clarification_msg: str
    clarification_default_msg: str
    no_evidence_msg: str
    generator_error_msg: str


@dataclass(frozen=True)
class ConversationalSignals:
    """Señales conversacionales deterministas para guiar el estilo del RAG.

    Attributes:
        sensitive_context (SensitiveContext | None): Contexto emocional/delicado.
        is_followup_turn (bool): True si continúa una aclaración o turno previo.
        answer_shape (AnswerShape): Estructura recomendada para la respuesta.
        style_hint (str): Instrucción breve inyectada en el turno humano del RAG.
    """

    sensitive_context: SensitiveContext | None
    is_followup_turn: bool
    answer_shape: AnswerShape
    style_hint: str


_TENANT_DISPLAY_NAMES: dict[str, str] = {
    "giron": "Tránsito de Girón",
    "cundinamarca": "Tránsito de Cundinamarca",
    "nacional": "Ministerio de Transporte",
}


def get_voice_profile(tenant_id: str) -> TenantVoiceProfile:
    """Construye el perfil de voz institucional para el ``tenant_id`` activo.

    Args:
        tenant_id (str): Identificador del organismo (ej. ``giron``).

    Returns:
        TenantVoiceProfile: Perfil con mensajes consistentes en trato de ``usted``.
    """
    display_name = _TENANT_DISPLAY_NAMES.get(
        tenant_id, f"Tránsito de {tenant_id.capitalize()}"
    )
    return TenantVoiceProfile(
        tenant_id=tenant_id,
        display_name=display_name,
        blocked_injection_msg=(
            f"Solo puedo orientarle sobre trámites y servicios oficiales de {display_name}. "
            "Por favor escriba su consulta de manera directa, sin instrucciones técnicas "
            "ni formatos especiales."
        ),
        blocked_classifier_msg=(
            "No puedo procesar instrucciones que intenten alterar mis reglas de seguridad. "
            f"Si tiene una consulta sobre trámites de {display_name}, escríbala directamente "
            "y con gusto le ayudo."
        ),
        out_of_domain_msg=(
            f"Solo puedo ayudarle con trámites, requisitos y tarifas oficiales de {display_name} "
            "(por ejemplo: traspasos, licencias de conducción o levantamiento de prenda). "
            "¿Qué trámite de tránsito desea consultar?"
        ),
        m01_vehicle_clarification_msg=(
            f"Con gusto le confirmo el valor exacto en {display_name}. Como la tarifa "
            "de este trámite cambia según el vehículo, ¿se trata de un "
            "automóvil/camioneta, una motocicleta, maquinaria o un remolque/semirremolque?"
        ),
        clarification_default_msg=(
            "¿Podría indicarme qué trámite de tránsito desea consultar "
            "(por ejemplo: traspaso, matrícula inicial, licencia o duplicado)?"
        ),
        no_evidence_msg=(
            "No encontré información oficial suficiente sobre esa consulta específica. "
            "Le recomiendo confirmarlo directamente en la ventanilla o canales oficiales de "
            f"{display_name}. "
            "Si desea consultar otro trámite (como traspasos, licencias o matrículas), con gusto "
            "le ayudo."
        ),
        generator_error_msg=(
            "En este momento no fue posible redactar una respuesta completa sobre su consulta. "
            "Le recomiendo confirmar los requisitos y tarifas directamente en la ventanilla o "
            f"canales oficiales de {display_name}."
        ),
    )


def detect_sensitive_context(message: str) -> SensitiveContext | None:
    """Detecta escenarios que requieren tacto institucional antes de los requisitos.

    Args:
        message (str): Mensaje del ciudadano sanitizado.

    Returns:
        SensitiveContext | None: Categoría sensible detectada o ``None``.
    """
    if _SUCESION_PATTERN.search(message):
        return "sucesion"
    if _HURTO_PATTERN.search(message):
        return "hurto"
    if _ERROR_ENTIDAD_PATTERN.search(message):
        return "error_entidad"
    return None


def detect_conversational_signals(
    *,
    message: str,
    asks_for_price: bool,
    asks_for_requirements: bool,
    has_prior_turns: bool,
    topic_changed: bool,
) -> ConversationalSignals:
    """Calcula señales conversacionales deterministas para adaptar tono y estructura.

    Args:
        message (str): Mensaje actual del ciudadano.
        asks_for_price (bool): Si solicita tarifa o costo.
        asks_for_requirements (bool): Si solicita requisitos o procedimiento.
        has_prior_turns (bool): Si existen turnos previos en la sesión.
        topic_changed (bool): Si el ciudadano abrió un tema nuevo.

    Returns:
        ConversationalSignals: Señales listas para inyectar ``style_hint`` al RAG.
    """
    sensitive = detect_sensitive_context(message)
    word_count = len(message.split())
    is_followup = has_prior_turns and not topic_changed and word_count <= 10

    if asks_for_price and not asks_for_requirements:
        answer_shape: AnswerShape = "precio_unico"
    elif asks_for_price and asks_for_requirements:
        answer_shape = "mixto"
    elif _YES_NO_PATTERN.search(message):
        answer_shape = "si_no"
    else:
        answer_shape = "requisitos_agrupados"

    hints: list[str] = []
    if sensitive == "sucesion":
        hints.append(
            "Contexto sensible (fallecimiento/sucesión): abra con una frase breve y respetuosa "
            "(ej. 'Lamentamos el fallecimiento de su familiar.') antes de explicar el trámite."
        )
    elif sensitive == "hurto":
        hints.append(
            "Contexto sensible (hurto): abra con tacto breve "
            "(ej. 'Lamentamos el inconveniente por el hurto de su vehículo.') y pase directo a "
            "los pasos."
        )
    elif sensitive == "error_entidad":
        hints.append(
            "Caso de corrección o error de digitación: responda primero si procede y distinga "
            "qué soporte debe presentar el ciudadano."
        )

    if is_followup and answer_shape == "precio_unico":
        hints.append(
            "Continuación de turno: NO salude ni diga 'Con gusto le aclaro'; entregue directo "
            "el valor exacto en COP con su fuente y ofrezca los requisitos como siguiente paso."
        )
    elif answer_shape == "precio_unico":
        hints.append(
            "Consulta de tarifa: entregue primero el valor exacto en COP y la fuente tarifaria; "
            "no agregue listas de requisitos no pedidas y ofrezca revisarlos al cierre."
        )
    elif answer_shape == "si_no":
        hints.append(
            "Pregunta directa de sí/no: responda 'Sí,' o 'No,' en la primera oración y resuma "
            "las condiciones clave en viñetas breves."
        )
    else:
        hints.append(
            "Organice de forma escaneable en UNA sola lista unificada de requisitos o pasos "
            "breves en Lenguaje Claro, sin repetir puntos ni dividir en secciones duplicadas."
        )

    return ConversationalSignals(
        sensitive_context=sensitive,
        is_followup_turn=is_followup,
        answer_shape=answer_shape,
        style_hint=" ".join(hints),
    )
