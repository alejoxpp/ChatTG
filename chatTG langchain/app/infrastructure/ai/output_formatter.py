"""Formateo determinista y normalización de salida para respuestas del chat."""

import logging
import re

LOGGER = logging.getLogger(__name__)

_ACRONYM_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\brunt\b", re.IGNORECASE), "RUNT"),
    (re.compile(r"\bsimit\b", re.IGNORECASE), "SIMIT"),
    (re.compile(r"\bsoat\b", re.IGNORECASE), "SOAT"),
    (re.compile(r"\bsicov\b", re.IGNORECASE), "SICOV"),
    (re.compile(r"\bdij[ií]n\b", re.IGNORECASE), "DIJÍN"),
    (re.compile(r"\bpse\b", re.IGNORECASE), "PSE"),
)

_ALLOWED_BRACKET_MARKERS: frozenset[str] = frozenset(
    {
        "[CEDULA_OCULTA]",
        "[PLACA_OCULTA]",
        "[TELEFONO_OCULTO]",
        "[CORREO_OCULTO]",
        "[CEDULA]",
        "[PLACA]",
        "[TELEFONO]",
        "[SIN_EVIDENCIA]",
    }
)
_BRACKET_PLACEHOLDER_PATTERN = re.compile(r"\[[^\[\]\n]{2,120}\]")
_PLACEHOLDER_KEYWORD_PATTERN = re.compile(
    r"\b(?:respuesta|incluir|insertar|tarifa|art[ií]culo|tr[aá]mite|valor|norma|documento|clase)\b",
    re.IGNORECASE,
)


def strip_leaked_placeholders(text: str) -> tuple[str, bool]:
    """Elimina corchetes de plantilla filtrados por el LLM sin tocar PII válido.

    Args:
        text (str): Respuesta generada por ``RAG_MODEL``.

    Returns:
        tuple[str, bool]: Tupla ``(texto_limpio, leaked_detected)``.
    """
    leaked = False

    def _replace_if_placeholder(match: re.Match[str]) -> str:
        nonlocal leaked
        token = match.group(0)
        if token.upper() in _ALLOWED_BRACKET_MARKERS:
            return token
        inner = token[1:-1].strip()
        if " " in inner or _PLACEHOLDER_KEYWORD_PATTERN.search(inner):
            leaked = True
            return ""
        return token

    cleaned = _BRACKET_PLACEHOLDER_PATTERN.sub(_replace_if_placeholder, text)
    if leaked:
        cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
        cleaned = re.sub(r"\s+([.,;:])", r"\1", cleaned)
        cleaned = re.sub(r"\.\s*\.", ".", cleaned)
    return cleaned.strip(), leaked


_SIN_EVIDENCIA_PREFIX_PATTERN = re.compile(
    r"^\s*\[SIN_EVIDENCIA\]\s*",
    re.IGNORECASE,
)
_SIN_EVIDENCIA_ANYWHERE_PATTERN = re.compile(
    r"\[SIN_EVIDENCIA\]\s*",
    re.IGNORECASE,
)
_FALLBACK_OPENING_PATTERN = re.compile(
    r"^\s*(?:lo\s+siento(?:,\s*pero)?\s+)?"
    r"(?:no\s+encontr[eé]\s+(?:la\s+)?informaci[oó]n\s+oficial"
    r"|no\s+cuento\s+con\s+(?:la\s+)?informaci[oó]n\s+oficial"
    r"|no\s+tengo\s+(?:la\s+)?informaci[oó]n\s+(?:cargada|oficial)"
    r"|en\s+este\s+momento\s+no\s+fue\s+posible\s+redactar)",
    re.IGNORECASE,
)


_EVIDENCE_GUARD_PATTERN = re.compile(
    r"(\$\s*\d[\d.,]*|art[ií]culo\s+\d+(?:\.\d+)*)",
    re.IGNORECASE,
)


def extract_fallback_signal(text: str) -> tuple[str, bool]:
    """Detecta señales de falta de evidencia y limpia el marcador interno.

    No marca como ``fallback`` respuestas mixtas que ya entregaron valores en
    pesos o artículos específicos respaldados.

    Args:
        text (str): Respuesta limpia generada por ``RAG_MODEL``.

    Returns:
        tuple[str, bool]: Tupla ``(texto_sin_marcador, is_fallback)``.
    """
    has_marker = bool(_SIN_EVIDENCIA_ANYWHERE_PATTERN.search(text))
    cleaned = _SIN_EVIDENCIA_PREFIX_PATTERN.sub("", text)
    cleaned = _SIN_EVIDENCIA_ANYWHERE_PATTERN.sub("", cleaned).strip()
    if has_marker:
        return cleaned, True
    if _EVIDENCE_GUARD_PATTERN.search(cleaned):
        return cleaned, False
    is_fallback = bool(_FALLBACK_OPENING_PATTERN.search(cleaned))
    return cleaned, is_fallback


_ORTHOGRAPHY_FIXES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bpaz\s+y\s+salvopor\b", re.IGNORECASE), "paz y salvo por"),
    (re.compile(r"\bpaz\s+y\s+salv(?:io|o|ó)\b", re.IGNORECASE), "paz y salvo"),
    (re.compile(r"\bFirmada\s+del\s+formato\b", re.IGNORECASE), "Firma del formato"),
    (re.compile(r"\bformato\s+unico\b", re.IGNORECASE), "Formato Único"),
    (re.compile(r"\bNecesitas\b"), "Necesita"),
    (re.compile(r"\bnecesitas\b"), "necesita"),
    (re.compile(r"\bte\s+recomiendo\b", re.IGNORECASE), "le recomiendo"),
    (re.compile(r"\bte\s+ayudo\b", re.IGNORECASE), "le ayudo"),
    (re.compile(r"\bpuedo\s+proporcionarte\b", re.IGNORECASE), "puedo proporcionarle"),
    (re.compile(r"\bpuedo\s+ayudarte\b", re.IGNORECASE), "puedo ayudarle"),
    (re.compile(r"\borientarte\b", re.IGNORECASE), "orientarle"),
    (re.compile(r"\bescribe\s+tu\b", re.IGNORECASE), "escriba su"),
    (re.compile(r"\btu\s+veh[ií]culo\b", re.IGNORECASE), "su vehículo"),
    (re.compile(r"\btu\s+tr[aá]mite\b", re.IGNORECASE), "su trámite"),
    (re.compile(r"\btu\s+licencia\b", re.IGNORECASE), "su licencia"),
    (re.compile(r"\bpara\s+que\s+puedas\b", re.IGNORECASE), "para que pueda"),
    (re.compile(r"\btienes\s+que\b", re.IGNORECASE), "tiene que"),
    (re.compile(r"\bdebes\b", re.IGNORECASE), "debe"),
    (re.compile(r"\best[eé]s\b", re.IGNORECASE), "esté"),
    (re.compile(r"\bhas\s+([a-záéíóúñ]+(?:ado|ido|to|so|cho))\b", re.IGNORECASE), r"ha \1"),
)


def _normalize_spanish_orthography(text: str) -> str:
    """Corrige errores ortográficos recurrentes en salidas de modelos 8B."""
    fixed = text
    for pattern, replacement in _ORTHOGRAPHY_FIXES:
        fixed = pattern.sub(replacement, fixed)
    return fixed


def _normalize_official_acronyms(text: str) -> str:
    """Normaliza la capitalización de siglas oficiales de tránsito en español.

    Args:
        text (str): Texto ya depurado de etiquetas HTML y ruido Markdown.

    Returns:
        str: Texto con siglas oficiales (RUNT, SIMIT, SOAT, SICOV, DIJÍN, PSE)
            capitalizadas uniformemente.
    """
    normalized = text
    for pattern, replacement in _ACRONYM_PATTERNS:
        normalized = pattern.sub(replacement, normalized)
    return normalized


_COMPLETE_END_PATTERN = re.compile(r"[.?!:)\]]\*{0,2}$")


def repair_truncated_output(text: str) -> tuple[str, bool]:
    """Detecta respuestas cortadas por límite de tokens y recorta hasta el último cierre válido.

    Args:
        text (str): Texto ya limpio generado por ``RAG_MODEL``.

    Returns:
        tuple[str, bool]: Tupla ``(texto_reparado, was_truncated)``.
    """
    stripped = text.strip()
    if not stripped or _COMPLETE_END_PATTERN.search(stripped):
        return stripped, False

    lines = stripped.splitlines()
    if len(lines) > 1:
        kept = list(lines[:-1])
        while kept and (
            not kept[-1].strip()
            or kept[-1].strip().endswith(":")
        ):
            kept.pop()
        candidate = "\n".join(kept).strip()
        if candidate and _COMPLETE_END_PATTERN.search(candidate):
            return candidate, True

    if len(stripped.split()) < 6:
        return stripped, False

    sentence_ends = [m.end() for m in re.finditer(r"[.?!](?=\s|$)", stripped)]
    if sentence_ends:
        return stripped[: sentence_ends[-1]].strip(), True

    return stripped, False


def clean_chat_output(
    text: str, strip_bold: bool = False, channel: str = "web_widget"
) -> str:
    """Limpia sintaxis Markdown ruidosa, etiquetas HTML y siglas de la respuesta.

    Actúa como red de seguridad determinista para evitar que el chat muestre
    encabezados ``#``, separadores ``---``, etiquetas ``<br>`` o siglas con
    capitalización rota como ``RuNT`` o ``simit``. En canal ``whatsapp``
    convierte ``**texto**`` al formato nativo ``*texto*`` salvo que
    ``strip_bold=True`` se solicite explícitamente.

    Args:
        text (str): Respuesta cruda generada por el modelo de lenguaje.
        strip_bold (bool): Si es ``True``, elimina negritas ``**...**``.
        channel (str): Canal destino (``web_widget`` o ``whatsapp``).

    Returns:
        str: Texto limpio, compacto y normalizado listo para el cliente.
    """
    cleaned = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    cleaned = re.sub(r"<(https?://[^>]+)>", r"\1", cleaned)
    cleaned = re.sub(r"</?[a-zA-Z][^>]*>", "", cleaned)
    cleaned = re.sub(r"(?m)^\s*#{1,6}\s*", "", cleaned)
    cleaned = re.sub(r"(?m)^\s*([-*_]){3,}\s*$", "", cleaned)

    if strip_bold:
        cleaned = re.sub(r"\*\*(.*?)\*\*", r"\1", cleaned)
    elif channel == "whatsapp":
        cleaned = re.sub(r"\*\*(.+?)\*\*", r"*\1*", cleaned)
    else:
        cleaned = re.sub(
            r"(?<!\*)\*([^\s*\n](?:[^*\n]*?[^\s*\n])?)\*(?!\*)",
            r"**\1**",
            cleaned,
        )

    cleaned, leaked = strip_leaked_placeholders(cleaned)
    if leaked:
        LOGGER.warning("Se detectaron y limpiaron placeholders de plantilla en salida RAG.")

    cleaned = _normalize_official_acronyms(cleaned)
    cleaned = _normalize_spanish_orthography(cleaned)
    cleaned = re.sub(r"([.!?])([¿¡])", r"\1 \2", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    cleaned, was_truncated = repair_truncated_output(cleaned)
    if was_truncated:
        LOGGER.warning("Respuesta truncada detectada y reparada")
    return cleaned.strip()
