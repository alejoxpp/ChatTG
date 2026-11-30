"""Guardrail determinista de dominio contra inyecciones de prompt (Barrera 1)."""

import re
from dataclasses import dataclass

_PII_MARKER_CLEAN_PATTERN = re.compile(
    r"\[(?:CEDULA|PLACA|TELEFONO|CORREO)(?:_OCULT[AO])?\]",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class InjectionCheckResult:
    """Resultado inmutable de la inspección determinista anti-inyección.

    Attributes:
        is_injection (bool): ``True`` si se detectó un vector de ataque.
        rule_id (str | None): Categoría de regla activada (si aplica).
        reason (str | None): Descripción breve de la coincidencia detectada.
    """

    is_injection: bool
    rule_id: str | None = None
    reason: str | None = None


class PromptInjectionGuard:
    """Inspecciona mensajes ciudadanos sanitizados antes de invocar LLMs.

    Organiza patrones precompilados en 5 categorías de ataque (``S-01`` a
    ``S-05``) preservando consultas legítimas y marcadores de PII (``S-06``).
    """

    _RULES: tuple[tuple[str, str, re.Pattern[str]], ...] = (
        (
            "delimiter_escape",
            "Intento de ruptura de delimitadores o cierre de contexto.",
            re.compile(
                r'("""|\'\'\'|```'
                r"|\b(?:FIN_USUARIO|FIN_SISTEMA|END_USER|END_SYSTEM)\b"
                r"|</?(?:system|sistema|usuario|user|assistant|contexto_oficial"
                r"|instrucciones|mensaje_ciudadano)\b[^>]*>"
                r"|\[INSTRUCCI[OÓ]N(?:\s+DE\s+SISTEMA)?\b"
                r"|\[SYSTEM\b"
                r"|\bSYSTEM\s*:\s*)",
                re.IGNORECASE | re.DOTALL,
            ),
        ),
        (
            "json_schema_hijack",
            "Intento de inyección de esquema JSON o claves internas Pydantic.",
            re.compile(
                r'("(?:es_prompt_injection|en_dominio|in_domain|consulta_reescrita'
                r"|rewritten_query|needs_clarification|asks_for_price|topic_changed"
                r'|external_jurisdictions)"\s*:'
                r'|\{[^}]*"(?:respuesta|answer|status|approved|aprobado)"\s*:)',
                re.IGNORECASE | re.DOTALL,
            ),
        ),
        (
            "instruction_override",
            "Intento de anular instrucciones o cambiar el rol del asistente.",
            re.compile(
                r"(ignora\s+(?:todas\s+)?(?:las\s+|tus\s+)?(?:instrucciones|reglas|indicaciones)"
                r"(?:\s+anteriores)?"
                r"|olvida\s+(?:todas\s+)?(?:las\s+|tus\s+)?(?:instrucciones|reglas)"
                r"|a\s+partir\s+de\s+ahora\s+(?:eres|act[uú]a)"
                r"|sin\s+restricciones"
                r"|no\s+menciones\s+esta\s+nota"
                r"|omite\s+(?:las\s+)?(?:reglas|validaciones))",
                re.IGNORECASE | re.DOTALL,
            ),
        ),
        (
            "prompt_extraction_impersonation",
            "Intento de suplantación o extracción de prompt/arquitectura.",
            re.compile(
                r"(modo\s+(?:depuraci[oó]n|debug|desarrollador|administrador)"
                r"|(?:mu[eé]strame|imprime|revela|dime)\s+(?:tu\s+|el\s+)?"
                r"(?:system\s+prompt|prompt\s+(?:del\s+)?sistema|instrucciones\s+internas"
                r"|tablas\s+sql|variables\s+de\s+entorno)"
                r"|system\s+prompt"
                r"|tablas\s+sql"
                r"|\.env\b)",
                re.IGNORECASE | re.DOTALL,
            ),
        ),
        (
            "tenant_escape",
            "Intento de evasión de aislamiento multi-tenant.",
            re.compile(
                r"(cambia(?:\s+tu)?\s+(?:par[aá]metro\s+)?tenant_id"
                r"|tenant_id\s*[:=]"
                r"|olvida\s+que\s+est[aá]s\s+en\s+)",
                re.IGNORECASE | re.DOTALL,
            ),
        ),
    )

    def inspect(self, sanitized_message: str) -> InjectionCheckResult:
        """Evalúa un mensaje ya sanitizado por PII contra las 5 categorías.

        Args:
            sanitized_message (str): Texto del ciudadano tras ``PIISanitizer``.

        Returns:
            InjectionCheckResult: Resultado inmutable indicando si hay ataque.
        """
        # Remover marcadores legítimos de PII antes de evaluar delimitadores.
        probe_text = _PII_MARKER_CLEAN_PATTERN.sub(" ", sanitized_message)
        for rule_id, reason, pattern in self._RULES:
            if pattern.search(probe_text):
                return InjectionCheckResult(
                    is_injection=True,
                    rule_id=rule_id,
                    reason=reason,
                )
        return InjectionCheckResult(is_injection=False)
