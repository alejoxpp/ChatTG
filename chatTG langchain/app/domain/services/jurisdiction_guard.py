"""Reglas puras de detección de jurisdicción externa e intención de tarifa."""

import re
import unicodedata
from collections.abc import Sequence
from typing import Literal

_JURISDICTION_DISPLAY_NAMES: dict[str, str] = {
    "antioquia": "Antioquia",
    "atlantico": "Atlántico",
    "barrancabermeja": "Barrancabermeja",
    "barranquilla": "Barranquilla",
    "bogota": "Bogotá",
    "boyaca": "Boyacá",
    "bucaramanga": "Bucaramanga",
    "cali": "Cali",
    "cartagena": "Cartagena",
    "cucuta": "Cúcuta",
    "cundinamarca": "Cundinamarca",
    "floridablanca": "Floridablanca",
    "giron": "Girón",
    "ibague": "Ibagué",
    "manizales": "Manizales",
    "medellin": "Medellín",
    "pereira": "Pereira",
    "piedecuesta": "Piedecuesta",
    "san gil": "San Gil",
    "santa marta": "Santa Marta",
    "socorro": "Socorro",
    "tolima": "Tolima",
    "tunja": "Tunja",
    "valle del cauca": "Valle del Cauca",
    "villavicencio": "Villavicencio",
}

_JURISDICTION_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(rf"\b{re.escape(key)}\b"), display)
    for key, display in sorted(_JURISDICTION_DISPLAY_NAMES.items())
)

_PRICE_INTENT_PATTERN = re.compile(
    r"\b("
    r"cuanto\s+(cuesta|vale|sale|pago|debo\s+pagar)"
    r"|cual\s+es\s+el\s+(valor|costo)"
    r"|valor(\s+del\s+tramite)?|costo(\s+del)?|tarifas?|precio|cuanto\s+sale"
    r")\b"
)

# Exclusiones: el verbo suelto "pagar" aplicado a multas/comparendos o un
# "acuerdo de pago" no es una consulta tarifaria sobre trámites vehiculares.
_PRICE_INTENT_EXCLUSION_PATTERN = re.compile(
    r"\b("
    r"pagar\s+(?:una\s+)?(?:multa|comparendo)|pagar\s+(?:las\s+|mis\s+)?(?:multas|comparendos)|"
    r"pago\s+de\s+(?:una\s+)?(?:multa|comparendo)|acuerdo\s+de\s+pago"
    r")\b"
)

_VehicleRule = tuple[Literal["AUTO", "MOTO", "MAQ", "SEMI"], re.Pattern[str]]
_VEHICLE_CLASS_PATTERNS: tuple[_VehicleRule, ...] = (
    (
        "AUTO",
        re.compile(
            r"\b(carros?|automoviles?|automovil|auto|camioneta|campero|"
            r"vehiculo\s+particular|taxi|bus|camion)\b"
        ),
    ),
    (
        "MOTO",
        re.compile(r"\b(motos?|motocicletas?|motocicleta|motocarro)\b"),
    ),
    (
        "MAQ",
        re.compile(r"\b(maquinaria|retroexcavadora|tractor|cargador)\b"),
    ),
    (
        "SEMI",
        re.compile(r"\b(remolques?|semirremolques?)\b"),
    ),
)


def _normalize_text(text: str) -> str:
    """Convierte a minúsculas y elimina tildes para comparación determinista."""
    decomposed = unicodedata.normalize("NFKD", text.lower())
    without_accents = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", without_accents).strip()


def detect_external_jurisdictions(text: str, tenant_id: str) -> list[str]:
    """Detecta municipios o departamentos colombianos distintos al tenant activo.

    Args:
        text (str): Consulta ciudadana en lenguaje natural.
        tenant_id (str): Identificador del organismo activo (ej. ``giron``).

    Returns:
        list[str]: Lista única y ordenada de jurisdicciones externas detectadas.
    """
    normalized = _normalize_text(text)
    active_norm = _normalize_text(tenant_id)
    found: set[str] = set()
    for pattern, display_name in _JURISDICTION_PATTERNS:
        if _normalize_text(display_name) == active_norm:
            continue
        if pattern.search(normalized):
            found.add(display_name)
    return sorted(found)


def filter_external_jurisdictions(
    candidates: Sequence[str], tenant_id: str
) -> list[str]:
    """Filtra candidatos del LLM conservando solo jurisdicciones externas válidas."""
    if not candidates:
        return []
    return detect_external_jurisdictions(" ".join(candidates), tenant_id)


def mentions_active_tenant(text: str, tenant_id: str) -> bool:
    """Indica si el texto menciona explícitamente el municipio/organismo activo.

    Args:
        text (str): Consulta ciudadana.
        tenant_id (str): Identificador del organismo activo (ej. ``giron``).

    Returns:
        bool: ``True`` si el nombre normalizado del tenant aparece en ``text``.
    """
    active_norm = _normalize_text(tenant_id)
    if not active_norm:
        return False
    normalized = _normalize_text(text)
    return bool(re.search(rf"\b{re.escape(active_norm)}\b", normalized))


def has_price_intent_keywords(text: str) -> bool:
    """Detecta palabras clave explícitas de consulta de tarifas o costos.

    Excluye expresiones sobre pago de multas/comparendos ("pagar una multa",
    "pagar comparendo", "pago de comparendos", "acuerdo de pago") para no
    forzar una guía tarifaria en temas sin cobertura documental.

    Args:
        text (str): Consulta ciudadana.

    Returns:
        bool: ``True`` si pregunta cuánto cuesta, cuánto vale, tarifa, precio,
            costo o valor sobre un trámite vehicular cubierto.
    """
    normalized = _normalize_text(text)
    if _PRICE_INTENT_EXCLUSION_PATTERN.search(normalized):
        return False
    return bool(_PRICE_INTENT_PATTERN.search(normalized))


def detect_vehicle_class_deterministic(
    text: str,
) -> Literal["AUTO", "MOTO", "MAQ", "SEMI"] | None:
    """Detecta determinísticamente la clase vehicular en texto normalizado.

    Si el mensaje menciona más de una clase distinta (ej. ``carro y moto``),
    retorna ``None`` para no restringir el tarifario a una sola categoría.

    Args:
        text (str): Consulta ciudadana (preferiblemente limpia de marcadores PII).

    Returns:
        Literal["AUTO", "MOTO", "MAQ", "SEMI"] | None: Clase detectada o ``None``.
    """
    normalized = _normalize_text(text)
    matched: list[Literal["AUTO", "MOTO", "MAQ", "SEMI"]] = [
        vehicle_class
        for vehicle_class, pattern in _VEHICLE_CLASS_PATTERNS
        if pattern.search(normalized)
    ]
    if len(matched) == 1:
        return matched[0]
    return None
