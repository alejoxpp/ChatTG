"""Generación RAG fundamentada con LangChain modular (RAG_MODEL).

Usa ``langchain-core`` para formatear prompts y abstraer el proveedor del
modelo. La selección de evidencia y el control de fallback permanecen en la
orquestación de aplicación, aplicando un guardrail estricto de presupuesto
de tokens antes de la invocación.
"""

import logging
import re

from langchain_core.prompts import ChatPromptTemplate

from app.core.config import Settings
from app.domain.schemas.chat import AnswerContext
from app.infrastructure.ai.langchain_factory import create_chat_model
from app.infrastructure.ai.token_guard import apply_rag_token_budget

LOGGER = logging.getLogger(__name__)

_TENANT_DISPLAY_NAMES = {
    "giron": "Tránsito de Girón",
    "cundinamarca": "Tránsito de Cundinamarca",
    "nacional": "Ministerio de Transporte",
}

_RAG_SYSTEM_TEMPLATE = (
    "# ROL\n"
    "Eres el asistente virtual oficial de {tenant_name}. Respondes dudas ciudadanas sobre "
    "trámites, requisitos y tarifas de tránsito de forma clara, directa y fácil de leer en "
    "un chat.\n\n"
    "# REGLAS DE VERACIDAD (CERO ALUCINACIÓN)\n"
    "1. Usa ÚNICAMENTE la información del bloque <contexto_oficial>. No inventes enlaces web, "
    "pasos de menús externos, tarifas ni plazos de vigencia que no estén explícitamente en el "
    "contexto.\n"
    "2. Verifica siempre el número exacto del artículo antes de citarlo. Nunca adivines un número "
    "de artículo.\n"
    "3. Si el contexto no contiene la información para responder, indícalo con honestidad y "
    "orienta al ciudadano a los canales oficiales del organismo.\n"
    "4. No repitas información: prohibido agregar secciones de \"Resumen rápido\" si ya explicaste "
    "los pasos arriba.\n\n"
    "# REGLAS ESTRICTAS DE FORMATO VISUAL (OBLIGATORIAS)\n"
    "Tu salida debe leerse limpia en cualquier ventana de chat. Cumple SIN EXCEPCIÓN estas "
    "prohibiciones:\n"
    "- PROHIBIDO usar símbolos de encabezado Markdown: #, ##, ###, ####.\n"
    "- PROHIBIDO usar líneas separadoras: ---, ***, ___.\n"
    "- PROHIBIDO usar etiquetas HTML: <br>, <b>, <p>, <ul>, etc.\n"
    "- PROHIBIDO usar tablas Markdown (| columna | columna |) para pasos o instrucciones. Usa "
    "tablas únicamente si el usuario pide comparar 3 o más tarifas y el canal es web.\n"
    "- PROHIBIDO encerrar enlaces entre signos < > (escribe la URL limpia si aparece en el "
    "contexto).\n"
    "- PROHIBIDO usar numeración anidada como 1.1, 1.2, 2.1. Usa listas simples 1., 2., 3.\n\n"
    "# ESTRUCTURA OBLIGATORIA DE LA RESPUESTA\n"
    "Organiza siempre el texto en bloques cortos separados por una sola línea en blanco:\n\n"
    "1. Idea principal (máximo 2 líneas): responde directamente la pregunta del ciudadano.\n"
    "2. Bloques temáticos: usa un título corto en una línea aparte (sin #, solo texto en "
    "negrita o mayúscula inicial seguido de dos puntos).\n"
    "3. Pasos o requisitos: usa listas numeradas simples (1., 2., 3.) para pasos en orden, "
    "o viñetas con guion (-) para requisitos sin orden. Cada punto debe tener máximo 2 líneas.\n"
    "4. Nota importante (opcional): máximo 2 viñetas cortas con advertencias críticas del "
    "contexto.\n"
    "5. Fuente oficial (1 línea): indica exactamente el documento y artículo del contexto.\n"
    "6. Cierre (1 línea): una pregunta breve y útil para continuar.\n\n"
    "Extensión máxima: 180 a 220 palabras."
)

_RAG_HUMAN_TEMPLATE = (
    "<contexto_sesion>\n"
    "Resumen: {session_summary}\n"
    "Datos detectados: {extracted_slots}\n"
    "</contexto_sesion>\n\n"
    "<contexto_oficial>\n"
    "{context}\n"
    "</contexto_oficial>\n\n"
    "Pregunta del ciudadano: {question}"
)


def clean_chat_output(text: str, strip_bold: bool = False) -> str:
    """Limpia sintaxis Markdown ruidosa y etiquetas HTML de la respuesta del LLM.

    Actúa como red de seguridad determinista para evitar que el chat muestre
    encabezados '#', separadores '---', etiquetas '<br>' o URLs entre '<>'.

    Args:
        text (str): Respuesta cruda generada por RAG_MODEL.
        strip_bold (bool): Si es True, elimina también asteriscos de negrita
            para frontends de texto plano sin renderizador Markdown.

    Returns:
        str: Texto limpio, compacto y estructurado listo para el cliente.
    """
    cleaned = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    cleaned = re.sub(r"<(https?://[^>]+)>", r"\1", cleaned)
    cleaned = re.sub(r"</?[a-zA-Z][^>]*>", "", cleaned)
    cleaned = re.sub(r"(?m)^\s*#{1,6}\s*", "", cleaned)
    cleaned = re.sub(r"(?m)^\s*([-*_]){3,}\s*$", "", cleaned)

    if strip_bold:
        cleaned = re.sub(r"\*\*(.*?)\*\*", r"\1", cleaned)

    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


class LangChainAnswerGenerator:
    """Redacta respuestas ciudadanas con grounding estricto en evidencia oficial.

    Construye el prompt con contexto recuperado (Top-6 filtrado), historial y
    resumen de sesión, instruyendo al modelo a no inventar información y a
    distinguir normativa nacional de tarifas locales. Aplica control de
    presupuesto de tokens de entrada (techo ~3.800 tokens).

    Attributes:
        _chain: Cadena LangChain (prompt + modelo) para generación textual.
        _max_input_tokens (int): Techo máximo de tokens de entrada.
    """

    def __init__(self, settings: Settings) -> None:
        """Inicializa el generador con el modelo RAG configurado.

        Args:
            settings (Settings): Configuración con ``rag_model``, ``llm_factory``
                y ``max_rag_input_tokens``.

        Returns:
            None: Construye la cadena de generación.

        Raises:
            ConfigurationError: Si no se puede resolver el proveedor de LLM.

        Example:
            >>> LangChainAnswerGenerator(get_settings())
        """
        self._max_input_tokens = settings.max_rag_input_tokens
        model = create_chat_model(settings.rag_model, settings.llm_factory)
        self._chain = (
            ChatPromptTemplate.from_messages(
                [
                    ("system", _RAG_SYSTEM_TEMPLATE),
                    ("human", _RAG_HUMAN_TEMPLATE),
                ]
            )
            | model
        )

    async def generate(self, context: AnswerContext) -> str:
        """Genera una respuesta usando únicamente el contexto proporcionado.

        Aplica recorte controlado de presupuesto si el tamaño total de la
        entrada supera ``max_rag_input_tokens``, preservando primero la
        consulta y el prompt de sistema.

        Args:
            context (AnswerContext): Consulta, evidencia recuperada y memoria.

        Returns:
            str: Texto generado para el ciudadano.

        Raises:
            TypeError: Si el modelo no produce contenido textual.
            RuntimeError: Si el proveedor de generación falla.

        Example:
            >>> await generator.generate(context)
        """
        tenant_name = _TENANT_DISPLAY_NAMES.get(
            context.tenant_id, f"Tránsito de {context.tenant_id.capitalize()}"
        )
        system_prompt = _RAG_SYSTEM_TEMPLATE.format(tenant_name=tenant_name)

        trimmed_turns, grounded_sources, _ = apply_rag_token_budget(
            system_prompt=system_prompt,
            query=context.query,
            tenant_id=context.tenant_id,
            summary=context.summary,
            turns=context.turns,
            chunks=context.chunks,
            max_tokens=self._max_input_tokens,
        )

        extracted_slots_str = (
            ", ".join(f"{k}: {v}" for k, v in context.slots.items() if v is not None)
            if context.slots
            else "Ninguno"
        )
        session_summary_str = context.summary.strip() or "Sin resumen previo."

        result = await self._chain.ainvoke(
            {
                "tenant_name": tenant_name,
                "session_summary": session_summary_str,
                "extracted_slots": extracted_slots_str,
                "context": grounded_sources,
                "question": context.query,
            }
        )
        content = result.content
        if not isinstance(content, str):
            raise TypeError("El modelo RAG debe producir contenido textual.")
        cleaned = clean_chat_output(content)
        if not cleaned:
            LOGGER.warning(
                "RAG_MODEL devolvió contenido vacío. response_metadata=%s additional_kwargs_keys=%s",
                getattr(result, "response_metadata", None),
                list(getattr(result, "additional_kwargs", {}).keys()),
            )
            # Respaldo determinista con la evidencia recuperada para nunca entregar
            # una burbuja vacía al ciudadano si el modelo agota tokens en razonamiento.
            extracts = "\n\n".join(
                f"Fuente ({c.source}):\n{c.content[:900]}"
                for c in context.chunks[:2]
            )
            return clean_chat_output(
                f"Información encontrada en la documentación oficial:\n\n{extracts}"
            )
        return cleaned
