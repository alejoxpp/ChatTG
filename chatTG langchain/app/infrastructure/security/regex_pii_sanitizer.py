"""Sanitizador PII basado en expresiones regulares para contexto colombiano.

Implementa el puerto de sanitización para enmascarar identificadores sensibles
(cédulas, placas y teléfonos) antes de persistir en base de datos o enviar
texto a modelos de lenguaje, apoyando el cumplimiento de la Ley 1581 de 2012.
"""

import re

_PII_TAG_PATTERN = re.compile(
    r"\[(?:PLACA|CEDULA|TELEFONO|CORREO)(?:_OCULT[AO])?\]",
    re.IGNORECASE,
)


def strip_pii_tags_for_llm(sanitized_text: str) -> str:
    """Elimina marcadores internos de PII antes de enviar el texto a un LLM.

    Recibe únicamente texto ya sanitizado por ``RegexPIISanitizer.sanitize`` y
    remueve los corchetes para evitar falsos positivos en ``FAST_MODEL`` o
    contaminación de embeddings, conservando el trámite y la clase vehicular.

    Args:
        sanitized_text (str): Mensaje previamente sanitizado (Ley 1581).

    Returns:
        str: Texto limpio y fluido sin corchetes de privacidad.
    """
    cleaned = _PII_TAG_PATTERN.sub("", sanitized_text)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r"\s+([,.;:?!¡])", r"\1", cleaned)
    cleaned = re.sub(r",([¿¡])", r", \1", cleaned)
    cleaned = re.sub(r"(?:,\s*){2,}", ", ", cleaned)
    return cleaned.strip(" ,")


class RegexPIISanitizer:
    """Enmascara datos personales mediante patrones regex conservadores.

    Esta implementación prioriza minimizar exposición de PII en la Fase 1.
    Puede sustituirse por detectores más avanzados sin modificar la capa de
    aplicación gracias al contrato ``PIISanitizerPort`` (OCP/DIP).

    Attributes:
        _patterns (tuple[tuple[re.Pattern[str], str], ...]): Patrones y
            reemplazos aplicados secuencialmente para correos, teléfonos,
            placas y cédulas colombianas.
    """

    _patterns: tuple[tuple[re.Pattern[str], str], ...] = (
        # Correos electrónicos
        (
            re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
            "[CORREO_OCULTO]",
        ),
        # Teléfonos móviles colombianos con prefijo +57 (detectar antes que cédulas)
        (
            re.compile(r"(?<!\d)(?:\+?57[\s.-]?)?3\d{2}[\s.-]?\d{3}[\s.-]?\d{4}(?!\d)"),
            "[TELEFONO_OCULTO]",
        ),
        # Placas de vehículos colombia formato ABC12D (moto/nuevo)
        (
            re.compile(r"(?<![A-Z0-9])[A-Z]{3}-?\d{2}[A-Z](?![A-Z0-9])", re.IGNORECASE),
            "[PLACA_OCULTA]",
        ),
        # Placas de vehículos colombia formato ABC123 o ABC-123 (particular)
        (
            re.compile(r"(?<![A-Z0-9])[A-Z]{3}-?\d{3}(?![A-Z0-9])", re.IGNORECASE),
            "[PLACA_OCULTA]",
        ),
        # Cédulas/documentos numéricos (6 a 10 dígitos) como patrón conservador
        (re.compile(r"(?<!\d)\d{6,10}(?!\d)"), "[CEDULA_OCULTA]"),
    )

    _OFFICIAL_ALLOWLIST_PATTERN: re.Pattern[str] = re.compile(
        r"(?:\(310\)\s*2445169|\b(?:\+?57[\s.-]?)?310[\s.-]?244[\s.-]?5169\b|"
        r"\b6917272\b|"
        r"\b[A-Za-z0-9._%+-]+@(?:transitodegiron\.com\.co|giron-santander\.gov\.co)\b)",
        re.IGNORECASE,
    )

    def sanitize(self, text: str) -> str:
        """Enmascara identificadores personales detectados en el texto.

        Preserva los canales institucionales públicos de Tránsito de Girón
        (teléfonos y correos oficiales) mientras oculta toda PII ciudadana.

        Args:
            text (str): Texto original del ciudadano, respuesta del modelo o
                contenido a persistir.

        Returns:
            str: Texto con patrones PII reemplazados por marcadores seguros.

        Raises:
            TypeError: Si ``text`` no es una cadena de caracteres.

        Example:
            >>> RegexPIISanitizer().sanitize("Mi cédula es 12345678 y placa ABC123")
            'Mi cédula es [CEDULA] y placa [PLACA]'
        """
        if not isinstance(text, str):
            raise TypeError("text debe ser de tipo str.")

        preserved: list[str] = []

        def _hold_official(match: re.Match[str]) -> str:
            token = f"__OFFICIAL_CONTACT_{len(preserved)}__"
            preserved.append(match.group(0))
            return token

        sanitized = self._OFFICIAL_ALLOWLIST_PATTERN.sub(_hold_official, text)
        for pattern, replacement in self._patterns:
            sanitized = pattern.sub(replacement, sanitized)
        for idx, original in enumerate(preserved):
            sanitized = sanitized.replace(f"__OFFICIAL_CONTACT_{idx}__", original)
        return sanitized
