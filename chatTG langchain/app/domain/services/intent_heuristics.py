"""Heurísticas deterministas de intención, seguimiento corto y tono ciudadano."""

import re
import unicodedata
from typing import Literal

from app.domain.services.jurisdiction_guard import (
    detect_vehicle_class_deterministic,
    has_price_intent_keywords,
)

SentimentTone = Literal["neutral", "empathy_loss", "empathy_frustration"]
UncoveredTransitTopic = Literal["multas_comparendos", "pico_y_placa", "patios_gruas"]
MetaConversationalIntent = Literal["capabilities", "greeting", "thanks_farewell"]

_TRAMITE_SWITCH_PATTERN = re.compile(
    r"\b("
    r"licencia|matricula|traspaso|duplicado|cancelacion|prenda|gravamen|"
    r"color|motor|traslado|radicado|rematricula|placa|cambiando\s+de\s+tema|"
    r"ahora\s+quiero|otra\s+consulta|otra\s+pregunta"
    r")\b"
)

_SUCESION_PATTERN = re.compile(
    r"\b(falleci[oó]|muri[oó]|sucesion|herencia|herederos|a\s+nombre\s+de\s+los\s+hijos|adjudicacion)\b"
)
_ORDINARIO_TRASPASO_PATTERN = re.compile(
    r"\b("
    r"poner(?:la|lo)?\s+a\s+mi\s+nombre|pasar(?:la|lo)?\s+a\s+mi\s+nombre|"
    r"cambiar(?:le)?\s+de\s+duen[oa]|cambiar\s+el\s+nombre\s+de\s+la\s+(?:moto|camioneta|carro)|"
    r"compre\s+una?\s+(?:moto|carro|camioneta|vehiculo)\s+de\s+segunda"
    r")\b"
)
_TRASLADO_PATTERN = re.compile(
    r"\b(traslad(?:ar|o)\s+(?:la\s+)?cuenta|traslado\s+de\s+matricula|radic(?:ar|ado)\s+(?:de\s+)?cuenta)\b"
)
_COMBUSTIBLE_PATTERN = re.compile(
    r"\b(gas\s+natural|gasolina\s+a\s+gas|cambio\s+de\s+combustible|conversion\s+a\s+gas|gnv)\b"
)
_COLOR_PATTERN = re.compile(
    r"\b(cambi(?:ar|o)\s+(?:el\s+|de\s+)?color|pintar\s+(?:el|la|mi)\s+(?:moto|carro|camioneta|vehiculo))\b"
)
_MOTOR_PATTERN = re.compile(r"\bcambi(?:ar|o)\s+(?:el\s+|de\s+)?motor\b")
_CARROCERIA_PATTERN = re.compile(r"\bcambi(?:ar|o)\s+(?:la\s+|de\s+)?carroceria\b")
_BLINDAJE_PATTERN = re.compile(r"\b(blindaje|blindar|desmonte\s+de\s+blindaje)\b")
_REGRABACION_PATTERN = re.compile(r"\b(regrabar|regrabacion)\b")
_SEDE_INFO_PATTERN = re.compile(
    r"\b("
    r"horarios?(?:\s+de\s+atenci[oó]n)?|atenci[oó]n\s+al\s+p[uú]blico|"
    r"(?:hay|tienen)\s+atenci[oó]n|"
    r"abren|cierran|atienden|trabajan|"
    r"direcci[oó]n\s+de\s+(?:la\s+)?(?:sede|tr[aá]nsito|secretar[ií]a)|"
    r"d[oó]nde\s+(?:queda|est[aá]\s+ubicad[oa])\s+(?:la\s+)?(?:sede|tr[aá]nsito|secretar[ií]a)|"
    r"ubicaci[oó]n\s+de\s+(?:la\s+)?(?:sede|tr[aá]nsito)|"
    r"tel[eé]fonos?\s+de\s+(?:la\s+)?(?:sede|tr[aá]nsito|secretar[ií]a)|"
    r"correos?\s+(?:de\s+contacto|institucionales)|canales\s+de\s+atenci[oó]n|"
    r"portal\s+web\s+oficial"
    r")\b"
)
_HORARIO_ATENCION_PATTERN = re.compile(
    r"\b("
    r"horarios?(?:\s+de\s+atenci[oó]n)?|"
    r"atenci[oó]n\s+al\s+p[uú]blico|"
    r"(?:hay|tienen)\s+atenci[oó]n|"
    r"abren|cierran|atienden|trabajan"
    r")\b"
)
_SPECIFIC_TRAMITE_EXCLUSION_PATTERN = re.compile(
    r"\b("
    r"traspaso|matr[ií]cula|matricular|licencia|renovar|recategoriz\w*|"
    r"duplicado|traslado|radicado|cancelaci[oó]n|rematr[ií]cula|"
    r"prenda|gravamen|sucesi[oó]n|leasing|cambio\s+de\s+(?:color|motor|combustible|placa|servicio)|"
    r"pico\s+y\s+placa|multas?|comparendos?|patios?|gr[uú]as?"
    r")\b"
)
_LEVANTAMIENTO_PATTERN = re.compile(
    r"\b((?:levantar|quitar(?:le)?|cancelar)\s+(?:la\s+)?prenda|"
    r"levantamiento\s+de\s+prenda|levantar\s+(?:el\s+)?gravamen)\b"
)
_PLACA_Y_LICENCIA_PATTERN = re.compile(
    r"(?=.*\bplacas?\b)(?=.*\b(?:licencia\s+de\s+transito|tarjeta\s+de\s+propiedad)\b)"
)

# Trámites SÍ cubiertos por la base documental vigente. Si el texto menciona
# alguno de estos, el tema NO se considera "sin cobertura" (blinda N-01).
_COVERED_TRAMITE_KEYWORDS: tuple[str, ...] = (
    "traspaso",
    "matricula",
    "matricular",
    "licencia",
    "renovar",
    "recategoriz",
    "duplicado",
    "traslado",
    "radicado",
    "cancelacion",
    "rematricula",
    "prenda",
    "gravamen",
    "alerta",
    "cambio de color",
    "cambio de motor",
    "cambio de combustible",
    "gas natural",
    "gnv",
    "carroceria",
    "blindaje",
    "regrab",
    "cambio de placa",
    "cambio de servicio",
    "certificado de tradicion",
    "inscripcion runt",
    "sucesion",
    "leasing",
    "error de digitacion",
    "horario",
    "horarios",
    "direccion",
    "ubicacion",
    "sede",
    "telefono",
    "telefonos",
    "canales",
)

# Patrones de temas de tránsito SIN cobertura documental actual.
# Solo se evalúan cuando NO hay un trámite cubierto en el mensaje (Paso 1).
_UNCOVERED_PATTERNS: dict[UncoveredTransitTopic, re.Pattern[str]] = {
    "multas_comparendos": re.compile(
        r"\b("
        r"multas?|comparendos?|fotomultas?|fotodetecci[oó]n(?:es)?|"
        r"infracci[oó]n(?:es)?|curso\s+pedag[oó]gico|"
        r"acuerdo\s+de\s+pago|simit"
        r")\b"
    ),
    "pico_y_placa": re.compile(
        r"\b("
        r"pico\s+y\s+placa"
        r")\b"
    ),
    "patios_gruas": re.compile(
        r"\b("
        r"\binmoviliza\w*|\bpatios?\b|\bgr[uú]as?\b"
        r")\b"
    ),
}

_EMPATHY_LOSS_PATTERN = re.compile(
    r"\b(falleci[oó]|muri[oó]|difunt[oa]|me\s+robaron|hurtaron|hurto)\b"
)
_EMPATHY_FRUSTRATION_PATTERN = re.compile(
    r"\b(que\s+(?:rabia|desgaste|desorden)|ya\s+fui\s+(?:dos|varias|\d+)\s+veces|"
    r"nadie\s+me\s+(?:dice|explica|ayuda)|estoy\s+cansad[oa])\b"
)


def _normalize(text: str) -> str:
    """Convierte a minúsculas y remueve tildes para comparación determinista."""
    decomposed = unicodedata.normalize("NFKD", text.lower())
    without_accents = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", without_accents).strip()


def is_short_vehicle_followup(text: str) -> bool:
    """Indica si el mensaje es un seguimiento corto que solo precisa la clase vehicular.

    Args:
        text (str): Mensaje ciudadano sanitizado.

    Returns:
        bool: ``True`` cuando tiene <= 6 palabras, menciona una clase vehicular y
            no introduce un cambio explícito de trámite.
    """
    normalized = _normalize(text)
    words = normalized.split()
    if not words or len(words) > 6:
        return False
    if _TRAMITE_SWITCH_PATTERN.search(normalized):
        return False
    return detect_vehicle_class_deterministic(normalized) is not None


def detect_tramite_deterministic(text: str) -> tuple[str | None, str | None]:
    """Detecta trámite y sub-intención específica ante lenguaje coloquial.

    Args:
        text (str): Consulta ciudadana sanitizada.

    Returns:
        tuple[str | None, str | None]: Par ``(tramite_sugerido, sub_intent)``.
    """
    normalized = _normalize(text)
    if _SUCESION_PATTERN.search(normalized):
        return "traspaso", "sucesion"
    if _ORDINARIO_TRASPASO_PATTERN.search(normalized):
        return "traspaso", "ordinario"
    if _TRASLADO_PATTERN.search(normalized):
        return "traslado_radicado", None
    if _COMBUSTIBLE_PATTERN.search(normalized):
        return "cambio_caracteristicas", "combustible"
    if _COLOR_PATTERN.search(normalized):
        return "cambio_caracteristicas", "color"
    if _MOTOR_PATTERN.search(normalized):
        return "cambio_caracteristicas", "motor"
    if _CARROCERIA_PATTERN.search(normalized):
        return "cambio_caracteristicas", "carroceria"
    if _BLINDAJE_PATTERN.search(normalized):
        return "cambio_caracteristicas", "blindaje"
    if _REGRABACION_PATTERN.search(normalized):
        return "cambio_caracteristicas", "regrabacion"
    if _LEVANTAMIENTO_PATTERN.search(normalized):
        return "alertas_gravamen", "levantamiento"
    if _PLACA_Y_LICENCIA_PATTERN.search(normalized):
        return "duplicado", "placa_y_licencia"
    if _SEDE_INFO_PATTERN.search(normalized):
        return "general_runt", "sede_info"
    return None, None


def is_horario_atencion_query(text: str) -> bool:
    """Detecta consultas sobre horarios de atención o días de apertura de la sede.

    Excluye consultas sobre trámites específicos o temas sin cobertura (como
    pico y placa) para no interferir con sus flujos propios.

    Args:
        text (str): Consulta ciudadana sanitizada.

    Returns:
        bool: ``True`` si la consulta trata sobre horarios o días de atención.
    """
    normalized = _normalize(text)
    if _SPECIFIC_TRAMITE_EXCLUSION_PATTERN.search(normalized):
        return False
    return bool(_HORARIO_ATENCION_PATTERN.search(normalized))


def detect_uncovered_transit_topic(text: str) -> UncoveredTransitTopic | None:
    """Detecta temas de tránsito sin cobertura documental actual.

    Paso 1 (Resguardo intacto): si el texto menciona un trámite cubierto por la
    base documental vigente (traspaso, matrícula, licencia de conducción,
    duplicado, etc.) o ``detect_tramite_deterministic`` retorna un trámite, se
    retorna ``None`` para blindar el flujo RAG (regla N-01) y permitir que
    continúe normalmente.

    Paso 2 (Cobertura amplia por raíz): solo cuando NO hay trámite cubierto,
    evalúa temas sin cobertura (multas/comparendos, pico y placa/horarios,
    patios/grúas) mediante detección de raíces temáticas.

    Args:
        text: Consulta ciudadana sanitizada.

    Returns:
        El tema sin cobertura detectado (``multas_comparendos``,
        ``pico_y_placa`` o ``patios_gruas``) o ``None`` si hay un
        trámite cubierto o no se detecta ningún tema sin cobertura.
    """
    normalized = _normalize(text)

    # Paso 1: Resguardo intacto — si hay un trámite cubierto, no es tema sin
    # cobertura. Esto blinda N-01 para consultas como traspaso con multa en SIMIT.
    tramite_detectado, _ = detect_tramite_deterministic(text)
    if tramite_detectado is not None:
        return None
    if any(kw in normalized for kw in _COVERED_TRAMITE_KEYWORDS):
        return None

    # Paso 2: Cobertura amplia por raíz, solo sin trámite cubierto.
    for topic, pattern in _UNCOVERED_PATTERNS.items():
        if pattern.search(normalized):
            return topic

    return None


def detect_uncovered_followup(
    text: str, last_user_message: str | None
) -> UncoveredTransitTopic | None:
    """Detecta seguimientos cortos/ambiguos a un turno previo sin cobertura.

    Evita que consultas como ``'donde puedo conseguir info'`` tras preguntar
    por multas pasen al RAG y recuperen trámites aleatorios.
    """
    if not last_user_message:
        return None
    normalized = _normalize(text)
    words = normalized.split()
    if not words or len(words) > 8:
        return None
    tramite_detectado, _ = detect_tramite_deterministic(text)
    if tramite_detectado is not None:
        return None
    if is_horario_atencion_query(text):
        return None
    if any(kw in normalized for kw in _COVERED_TRAMITE_KEYWORDS):
        return None
    return detect_uncovered_transit_topic(last_user_message)


def detect_user_sentiment_tone(text: str) -> SentimentTone:
    """Clasifica el tono emocional del ciudadano para modular apertura empática.

    Args:
        text (str): Consulta ciudadana sanitizada.

    Returns:
        SentimentTone: ``'empathy_loss'``, ``'empathy_frustration'`` o ``'neutral'``.
    """
    normalized = _normalize(text)
    if _EMPATHY_LOSS_PATTERN.search(normalized):
        return "empathy_loss"
    if _EMPATHY_FRUSTRATION_PATTERN.search(normalized):
        return "empathy_frustration"
    return "neutral"


# Patrones de intenciones conversacionales/meta (preguntas sobre el asistente,
# saludos simples y despedidas/agradecimientos).
_META_CAPABILITIES_PATTERN = re.compile(
    r"\b("
    r"que\s+(?:puedes|puede|sabes|sabe)\s+hacer|que\s+haces|"
    r"para\s+que\s+(?:sirves|sirve)|en\s+que\s+(?:tramites\s+)?me\s+(?:puedes|puede)\s+ayudar|"
    r"como\s+me\s+(?:puedes|puede)\s+ayudar|"
    r"(?:en\s+)?que\s+tramites\s+(?:manej\w*|conoc\w*|atend\w*|atiend\w*|cubr\w*|hay)|"
    r"que\s+servicios\s+ofreces|quien\s+eres|que\s+eres|como\s+funcionas"
    r")\b"
)

_META_GREETING_PATTERN = re.compile(
    r"\b("
    r"hola|buenos\s+dias|buenas\s+tardes|buenas\s+noches|buenas|saludos|"
    r"que\s+tal|hey|hola\s+chattg|hola\s+buen\s+dia"
    r")\b"
)

_META_THANKS_FAREWELL_PATTERN = re.compile(
    r"\b("
    r"gracias|muchas\s+gracias|mil\s+gracias|listo\s+gracias|perfecto\s+gracias|"
    r"chao|adios|hasta\s+luego|nos\s+vemos"
    r")\b"
)

_META_SINGLE_WORDS = frozenset({"ayuda", "menu"})


def detect_meta_conversational_intent(text: str) -> MetaConversationalIntent | None:
    """Detecta intenciones conversacionales/meta (capacidades, saludos, despedidas).

    Compuerta de resguardo: si el mensaje menciona un trámite cubierto, un precio,
    un tema de tránsito sin cobertura o es un seguimiento corto de vehículo,
    retorna ``None`` para que siga su flujo normal (cortocircuito de tema no
    cubierto o pipeline RAG) y evitar falsos positivos en mensajes compuestos
    (ej. ``"hola, cuanto cuesta un traspaso"``).

    Paso 2 (clasificación limpia): solo cuando el mensaje superó el resguardo,
    evalúa capacidades (máx ~12 palabras), saludos (máx 6 palabras) y
    despedidas/agradecimientos (máx 6 palabras).

    Args:
        text: Consulta ciudadana sanitizada.

    Returns:
        ``"capabilities"``, ``"greeting"``, ``"thanks_farewell"`` o ``None``.
    """
    normalized = _normalize(text)
    words = normalized.split()
    word_count = len(words)

    # Compuerta de resguardo: no clasificar como meta si hay contenido de dominio.
    tramite_detectado, _ = detect_tramite_deterministic(text)
    if tramite_detectado is not None:
        return None
    if any(kw in normalized for kw in _COVERED_TRAMITE_KEYWORDS):
        return None
    if has_price_intent_keywords(text):
        return None
    if detect_uncovered_transit_topic(text) is not None:
        return None
    if is_short_vehicle_followup(text):
        return None

    # Clasificación limpia por tipo de intención.
    if word_count <= 12:
        if _META_CAPABILITIES_PATTERN.search(normalized):
            return "capabilities"
        if word_count <= 1 and normalized in _META_SINGLE_WORDS:
            return "capabilities"
    if word_count <= 6:
        if _META_GREETING_PATTERN.search(normalized):
            return "greeting"
        if _META_THANKS_FAREWELL_PATTERN.search(normalized):
            return "thanks_farewell"

    return None
