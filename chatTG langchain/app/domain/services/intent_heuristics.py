"""Heurísticas deterministas de intención, seguimiento corto y tono ciudadano."""

import re
import unicodedata
from typing import Literal

from app.domain.services.jurisdiction_guard import detect_vehicle_class_deterministic

SentimentTone = Literal["neutral", "empathy_loss", "empathy_frustration"]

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
_LEVANTAMIENTO_PATTERN = re.compile(
    r"\b(levantar\s+(?:la\s+)?prenda|levantamiento\s+de\s+prenda|quitar\s+(?:la\s+)?prenda|levantar\s+(?:el\s+)?gravamen)\b"
)
_PLACA_Y_LICENCIA_PATTERN = re.compile(
    r"(?=.*\bplacas?\b)(?=.*\b(?:licencia\s+de\s+transito|tarjeta\s+de\s+propiedad)\b)"
)

_EMPATHY_LOSS_PATTERN = re.compile(
    r"\b(falleci[oó]|muri[oó]|difunt[oa]|me\s+robaron|hurtaron|hurto)\b"
)
_EMPATHY_FRUSTRATION_PATTERN = re.compile(
    r"\b(que\s+rabia|ya\s+fui\s+(?:dos|varias|\d+)\s+veces|nadie\s+me\s+dice|que\s+desorden|estoy\s+cansad[oa])\b"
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
    if _LEVANTAMIENTO_PATTERN.search(normalized):
        return "alertas_gravamen", "levantamiento"
    if _PLACA_Y_LICENCIA_PATTERN.search(normalized):
        return "duplicado", "placa_y_licencia"
    return None, None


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
