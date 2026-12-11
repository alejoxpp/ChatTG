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

_EMOJI_PATTERN = re.compile(
    "["
    "\U0001F600-\U0001F64F"  # emoticons
    "\U0001F300-\U0001F5FF"  # misc symbols and pictographs
    "\U0001F680-\U0001F6FF"  # transport and map
    "\U0001F1E0-\U0001F1FF"  # regional indicators
    "\U00002600-\U000027BF"  # misc symbols
    "\U000024C2-\U0001F251"  # enclosed chars
    "\U0001F900-\U0001F9FF"  # supplemental symbols
    "\U0001FA70-\U0001FAFF"  # symbols extended-A
    "\U00002702-\U000027B0"  # dingbats
    "\ufe0f"  # variation selector-16
    "]+",
    flags=re.UNICODE,
)


def strip_emojis(text: str) -> str:
    """Elimina emojis Unicode del texto sin tocar tildes, ñ, ¿, ¡, $ ni puntuación.

    Args:
        text (str): Texto que puede contener emojis.

    Returns:
        str: Texto sin emojis y con espacios sobrantes limpiados.
    """
    cleaned = _EMOJI_PATTERN.sub("", text)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r"\s+([.,;:])", r"\1", cleaned)
    cleaned = re.sub(r"\n{2,}", "\n\n", cleaned)
    return cleaned.strip()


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
    r"(?:lo\s+siento(?:,\s*pero)?\s+)?"
    r"(?:no\s+puedo\s+(?:proporcionar|confirmar|dar)\s+informaci[oó]n"
    r"|no\s+tengo\s+(?:la\s+)?informaci[oó]n(?:\s+\w+){0,3}\s+(?:sobre|de|para|acerca|oficial|cargada)"
    r"|no\s+tengo\s+acceso\s+a\s+informaci[oó]n"
    r"|no\s+(?:encontr[eé]|cuento\s+con)\s+informaci[oó]n"
    r"|no\s+se\s+proporciona\s+una\s+fuente\s+espec[ií]fica"
    r"|en\s+este\s+momento\s+no\s+fue\s+posible\s+redactar)",
    re.IGNORECASE,
)

_FALLBACK_NO_TABLA_PATTERN = re.compile(
    r"\bno\s+se\s+cuenta\s+con\s+(?:la\s+)?(?:tabla|informaci[oó]n)",
    re.IGNORECASE,
)


_EVIDENCE_GUARD_PATTERN = re.compile(
    r"(\$\s*\d{1,3}(?:\.\d{3})+|Resoluci[oó]n\s+20233040017145|Art[ií]culo\s+5\.)",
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
    head = cleaned[:220]
    is_fallback = bool(
        _FALLBACK_OPENING_PATTERN.search(head)
        or _FALLBACK_NO_TABLA_PATTERN.search(head)
        or re.search(
            r"no\s+se\s+proporciona\s+una\s+fuente\s+espec[ií]fica",
            cleaned,
            re.IGNORECASE,
        )
    )
    return cleaned, is_fallback


_ORTHOGRAPHY_FIXES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bpaz\s+y\s+salvopor\b", re.IGNORECASE), "paz y salvo por"),
    (
        re.compile(r"\bno\s+est[eé]\s+salvado\s+por\s+concepto\s+de\s+multas\b", re.IGNORECASE),
        "esté a paz y salvo por concepto de multas",
    ),
    (re.compile(r"\bpaz\s+y\s+salv(?:io|o|ó)\b", re.IGNORECASE), "paz y salvo"),
    (re.compile(r"\bFirmada\s+del\s+formato\b", re.IGNORECASE), "Firma del formato"),
    (re.compile(r"\bformato\s+unico\b", re.IGNORECASE), "Formato Único"),
    (
        re.compile(r"\ben\s+el\s+contexto\s+proporcionado\b", re.IGNORECASE),
        "en la información oficial cargada",
    ),
    (re.compile(r"\bimagen\s+de\s+las\s+impresiones\b", re.IGNORECASE), "imagen de las improntas"),
    (re.compile(r"\badherir\s+las\s+impresiones\b", re.IGNORECASE), "adherir las improntas"),
    (re.compile(r"\bimpresionas\b", re.IGNORECASE), "improntas"),
    (
        re.compile(r"\bcertificado\s+individual\s+de\s+duana\b", re.IGNORECASE),
        "certificado individual de aduana",
    ),
    (
        re.compile(r"\bjuicios\s+realizados\s+que\s+acrediten\b", re.IGNORECASE),
        "juzgamientos realizados que acrediten",
    ),
    (re.compile(r"\bNecesitas\b"), "Necesita"),
    (re.compile(r"\bnecesitas\b"), "necesita"),
    (re.compile(r"\bNecesitar[aá]s\b"), "Necesitará"),
    (re.compile(r"\bnecesitar[aá]s\b"), "necesitará"),
    (re.compile(r"\bPuedes\b"), "Puede"),
    (re.compile(r"\bpuedes\b"), "puede"),
    (re.compile(r"\bTienes\b"), "Tiene"),
    (re.compile(r"\btienes\b"), "tiene"),
    (re.compile(r"\bDeseas\b"), "Desea"),
    (re.compile(r"\bdeseas\b"), "desea"),
    (re.compile(r"\bTengas\b"), "Tenga"),
    (re.compile(r"\btengas\b"), "tenga"),
    (re.compile(r"\brevises\b", re.IGNORECASE), "revise"),
    (re.compile(r"\bconsultes\b", re.IGNORECASE), "consulte"),
    (re.compile(r"\best[aá]s\s+(?:inscrito|escrito)\b", re.IGNORECASE), "está inscrito"),
    (re.compile(r"\best[aá]s\s+a\s+paz\s+y\s+salvo\b", re.IGNORECASE), "está a paz y salvo"),
    (re.compile(r"\bhayas\s+realizado\b", re.IGNORECASE), "haya realizado"),
    (re.compile(r"\bhayas\s+cumplido\b", re.IGNORECASE), "haya cumplido"),
    (re.compile(r"\bcumpliste\b", re.IGNORECASE), "cumplió"),
    (re.compile(r"\bte\s+otorgar[aá]\b", re.IGNORECASE), "le otorgará"),
    (re.compile(r"\bte\s+sugiero\b", re.IGNORECASE), "le sugiero"),
    (re.compile(r"\bte\s+recomiendo\b", re.IGNORECASE), "le recomiendo"),
    (re.compile(r"\bte\s+ayudo\b", re.IGNORECASE), "le ayudo"),
    (
        re.compile(
            r"\bimpresoras\b(?=.{0,60}(?:guarismos|motor|serie|chasis|vin|placa|veh[ií]culo|qr))",
            re.IGNORECASE,
        ),
        "improntas",
    ),
    (re.compile(r"\blicencia\s+de\s+tr[aá]fico\b", re.IGNORECASE), "licencia de tránsito"),
    (re.compile(r"\bpuedo\s+proporcionarte\b", re.IGNORECASE), "puedo proporcionarle"),
    (re.compile(r"\bpuedo\s+ayudarte\b", re.IGNORECASE), "puedo ayudarle"),
    (re.compile(r"\bayudarte\b", re.IGNORECASE), "ayudarle"),
    (re.compile(r"\bpresentarte\b", re.IGNORECASE), "presentarse"),
    (re.compile(r"\bproporcionarte\b", re.IGNORECASE), "proporcionarle"),
    (re.compile(r"\borientarte\b", re.IGNORECASE), "orientarle"),
    (re.compile(r"\bescribe\s+tu\b", re.IGNORECASE), "escriba su"),
    (re.compile(r"\btu\s+carro\b", re.IGNORECASE), "su carro"),
    (re.compile(r"\btu\s+moto\b", re.IGNORECASE), "su moto"),
    (re.compile(r"\btu\s+veh[ií]culo\b", re.IGNORECASE), "su vehículo"),
    (re.compile(r"\btu\s+tr[aá]mite\b", re.IGNORECASE), "su trámite"),
    (re.compile(r"\btu\s+licencia\b", re.IGNORECASE), "su licencia"),
    (re.compile(r"\btu\s+nueva\s+c[eé]dula\b", re.IGNORECASE), "su nueva cédula"),
    (re.compile(r"\btu\s+nuevo\s+documento\b", re.IGNORECASE), "su nuevo documento"),
    (re.compile(r"\btu\s+documento\b", re.IGNORECASE), "su documento"),
    (re.compile(r"\btu\s+nueva\s+condici[oó]n\b", re.IGNORECASE), "su nueva condición"),
    (re.compile(r"\btu\s+situaci[oó]n\b", re.IGNORECASE), "su situación"),
    (re.compile(r"\bRecuerda\s+que\b"), "Recuerde que"),
    (re.compile(r"\bVerifica\s+que\b"), "Verifique que"),
    (re.compile(r"\bPresenta\s+la\b"), "Presente la"),
    (re.compile(r"\bPaga\s+la\s+"), "Pague la "),
    (re.compile(r"\bPaga\s+el\s+"), "Pague el "),
    (re.compile(r"\bAsegúrate\b"), "Asegúrese"),
    (re.compile(r"(?:^|[\-\*•\s])Consulta\s+"), "Consulte "),
    (re.compile(r"(?:^|[\-\*•\s])Revisa\s+"), "Revise "),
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
    if not stripped:
        return stripped, False

    lines = stripped.splitlines()
    removed_orphan = False
    while len(lines) > 1 and (
        not lines[-1].strip() or lines[-1].strip().rstrip("*").endswith(":")
    ):
        if lines[-1].strip().rstrip("*").endswith(":"):
            removed_orphan = True
        lines.pop()
    if removed_orphan:
        cleaned_orphan = "\n".join(lines).strip()
        if cleaned_orphan and _COMPLETE_END_PATTERN.search(cleaned_orphan):
            return cleaned_orphan, True
        stripped = cleaned_orphan

    if _COMPLETE_END_PATTERN.search(stripped):
        return stripped, False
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
    text: str, *, allow_emojis: bool = False, strip_bold: bool = False, channel: str = "web_widget"
) -> str:
    """Limpia sintaxis Markdown ruidosa, etiquetas HTML y siglas de la respuesta.

    Actúa como red de seguridad determinista para evitar que el chat muestre
    encabezados ``#``, separadores ``---``, etiquetas ``<br>`` o siglas con
    capitalización rota como ``RuNT`` o ``simit``. Cuando ``allow_emojis`` es
    ``False`` (por defecto) elimina todos los emojis Unicode. Cuando
    ``strip_bold`` es ``True`` elimina las negritas ``**...**``. En canal
    ``whatsapp`` convierte ``**texto**`` al formato nativo ``*texto*``
    preservando las viñetas.

    Args:
        text (str): Respuesta cruda generada por el modelo de lenguaje.
        allow_emojis (bool): Si es ``True``, conserva emojis en la salida.
        strip_bold (bool): Si es ``True``, elimina negritas ``**...**``.
        channel (str): Canal de destino (``web_widget`` o ``whatsapp``).

    Returns:
        str: Texto limpio, compacto y normalizado listo para el cliente.
    """
    cleaned = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    cleaned = re.sub(r"<(https?://[^>]+)>", r"\1", cleaned)
    cleaned = re.sub(r"</?[a-zA-Z][^>]*>", "", cleaned)
    cleaned = re.sub(r"(?m)^\s*#{1,6}\s*", "", cleaned)
    cleaned = re.sub(r"(?m)^\s*([-*_]){3,}\s*$", "", cleaned)
    cleaned = re.sub(r"(?im)^\s*Fuente:\s*No se proporciona.*$", "", cleaned)
    cleaned = re.sub(
        r"(?im)^\s*Art[ií]culo:\s*El tr[aá]mite .*Tarifario Oficial.*$",
        "",
        cleaned,
    )

    if strip_bold:
        cleaned = re.sub(r"\*\*(.*?)\*\*", r"\1", cleaned)
    elif channel == "whatsapp":
        cleaned = re.sub(r"\*\*(.+?)\*\*", r"*\1*", cleaned)
    else:
        cleaned = re.sub(
            r"(?<!\*)\*([^\s*\n](?:[^\*\n]*?[^\s*\n])?)\*(?!\*)",
            r"**\1**",
            cleaned,
        )

    if not allow_emojis:
        cleaned = strip_emojis(cleaned)

    cleaned, leaked = strip_leaked_placeholders(cleaned)
    if leaked:
        LOGGER.warning("Se detectaron y limpiaron placeholders de plantilla en salida RAG.")

    # Fugas internas: reemplaza referencias a mecánica interna por redacción ciudadana.
    cleaned = re.sub(
        r"según el contexto proporcionado",
        "en la información oficial disponible",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"en los documentos cargados",
        "en la información oficial disponible",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"en mi base de datos",
        "en la información oficial disponible",
        cleaned,
        flags=re.IGNORECASE,
    )

    cleaned = re.sub(r"(?i)artículo 5.3.12.1.*", "", cleaned, flags=re.DOTALL | re.IGNORECASE)
    cleaned = re.sub(r"(?i)artículo 5.3.12.1.*", "", cleaned, flags=re.DOTALL | re.IGNORECASE)
    cleaned = re.sub(r"(?i)artículo 5.3.12.1.*", "", cleaned, flags=re.DOTALL | re.IGNORECASE)
    cleaned = _normalize_official_acronyms(cleaned)
    # Remove specific unwanted sections from horario responses
    cleaned = re.sub(r"(?i)Requisitos para el cambio de servicio:.*", "", cleaned, flags=re.DOTALL)
    cleaned = re.sub(r"(?i)Siguiente paso:.*", "", cleaned, flags=re.DOTALL)
    cleaned = re.sub(r"(?i)art[íi]culo 5.3.12.1.*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"(?i)artículo 5.3.12.1.*", "", cleaned, flags=re.DOTALL | re.IGNORECASE)
    cleaned = re.sub(r"(?i)artículo 5.3.12.1.*", "", cleaned, flags=re.DOTALL | re.IGNORECASE)
    cleaned = re.sub(r"(?i)artículo 5.3.12.1.*", "", cleaned, flags=re.DOTALL | re.IGNORECASE)
    cleaned = _normalize_official_acronyms(cleaned)
    cleaned = _normalize_spanish_orthography(cleaned)
    cleaned = re.sub(r"\*\*(usted)\*\*", r"\1", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"(?m)^debe\s+", "Debe ", cleaned)
    cleaned = re.sub(r"([.!?])([¿¡])", r"\1 \2", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    cleaned, was_truncated = repair_truncated_output(cleaned)
    if was_truncated:
        LOGGER.warning("Respuesta truncada detectada y reparada")
    return cleaned.strip()
