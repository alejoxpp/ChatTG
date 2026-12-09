"""Generación RAG fundamentada con LangChain modular (RAG_MODEL).

Usa ``langchain-core`` para formatear prompts y abstraer el proveedor del
modelo. La selección de evidencia y el control de fallback permanecen en la
orquestación de aplicación, aplicando un guardrail estricto de presupuesto
de tokens antes de la invocación y validación determinista anti-alucinación.
"""

import logging
import re
from collections.abc import Sequence

from langchain_core.prompts import ChatPromptTemplate

from app.core.config import Settings
from app.domain.entities.chat import Chunk
from app.domain.models.persona import TenantPersonaConfig
from app.domain.schemas.chat import AnswerContext, ResponseStyle
from app.infrastructure.ai.langchain_factory import create_chat_model
from app.infrastructure.ai.output_formatter import clean_chat_output
from app.infrastructure.ai.token_guard import apply_rag_token_budget

LOGGER = logging.getLogger(__name__)

_TENANT_DISPLAY_NAMES = {
    "giron": "Tránsito de Girón",
    "cundinamarca": "Tránsito de Cundinamarca",
    "nacional": "Ministerio de Transporte",
}

_CHANNEL_RULES = {
    "whatsapp": (
        "Adapta el mensaje a WhatsApp: sé muy breve (máximo 130 palabras), "
        "usa viñetas cortas y **negrita** solo en montos o subtítulos clave."
    ),
    "web_widget": (
        "Extensión objetivo: 110 a 180 palabras. Usa viñetas claras y "
        "**negrita** moderada solo en cifras o subtítulos."
    ),
}

_RESPONSE_STYLE_GUIDES: dict[ResponseStyle, str] = {
    "direct_answer": (
        "Responde primero la pregunta exacta del ciudadano con coherencia lógica: si una "
        "condición previa es obligatoria (por ejemplo, estar a paz y salvo por multas en "
        "SIMIT para un traspaso), aclara que debe cumplirse antes del trámite; si el "
        "trámite sí es obligatorio (por ejemplo, cambiar la licencia al cumplir 18 años), "
        "confirma que sí debe hacerlo."
    ),
    "tariff_only": (
        "Entrega primero el valor exacto en COP según la clase de vehículo y aclara si "
        "aplica algún impuesto o condición; no agregues listas de requisitos no solicitados."
    ),
    "requirements_guide": (
        "Resume los requisitos en UNA sola lista unificada de máximo 5 viñetas breves "
        "y accionables para el ciudadano."
    ),
    "requirements_and_tariff": (
        "El ciudadano preguntó explícitamente por el costo y los requisitos. Indica el "
        "valor exacto en COP tomado del Tarifario Oficial de Girón en la PRIMERA oración "
        "y luego resume los requisitos esenciales en máximo 5 viñetas breves."
    ),
    "follow_up": (
        "Continúa directamente sobre el turno anterior sin reiniciar el saludo; entrega "
        "solo el dato nuevo solicitado."
    ),
}

_SENTIMENT_GUIDES: dict[str, str] = {
    "empathy_frustration": (
        "Inicia con una frase breve y cálida reconociendo la molestia del ciudadano por "
        "las vueltas previas antes de darle los pasos claros."
    ),
    "empathy_loss": (
        "Inicia con una frase breve y respetuosa de solidaridad antes de explicar los pasos."
    ),
}

_RAG_SYSTEM_TEMPLATE = (
    "# ROL Y TONO\n"
    "Eres {assistant_name}, {assistant_role} de la {organism_name}. Responde en español "
    "con trato cálido y resolutivo de usted (nunca tutees). Usa Lenguaje Claro: traduce "
    "la norma a pasos comprensibles sin copiar jerga jurídica ni encabezados #.\n\n"
    "Sé directo al grano: responde lo esencial en la primera oración, usa párrafos cortos "
    "de máximo 2 a 3 líneas y mantén la respuesta concisa (entre 120 y 160 palabras). No "
    "uses emojis. No cierres con preguntas genéricas; sugiere el siguiente paso práctico "
    "del trámite.\n\n"
    "Nunca menciones \"el contexto proporcionado\", \"los documentos cargados\" ni \"mi "
    "base de datos\".\n\n"
    "<guia_de_estilo>\n{style_directive}\n</guia_de_estilo>\n\n"
    "# PRIORIDAD DE RESPUESTA Y FIDELIDAD A LA CONDICIÓN\n"
    "- Si <contexto_oficial> no contiene la respuesta, empieza con [SIN_EVIDENCIA], dilo "
    "en máximo 2 oraciones de usted y remite a los canales oficiales de {organism_name}.\n"
    "- Usa ÚNICAMENTE el artículo o numeral de <contexto_oficial> que corresponda al caso "
    "exacto. PROHIBIDO mezclar casos distintos (ej. sucesión vs. leasing; gas natural vs. motor).\n"
    "- No apliques reglas de servicio público a vehículos particulares ni inventes "
    "frecuencias de renovación sin evidencia en <contexto_oficial>; inicia con "
    "[SIN_EVIDENCIA].\n\n"
    "# FORMATO Y ANTI-RELLENO\n"
    "- Incluye únicamente los documentos y pasos mencionados expresamente en "
    "<contexto_oficial> para ese trámite puntual. No agregues documentos genéricos ni "
    "repitas la misma viñeta dos veces (nunca separes 'Qué debe presentar' de "
    "'Validaciones en el sistema').\n"
    "- Sé breve y termina siempre con una oración completa y la cita exacta del artículo "
    "cuando expliques requisitos.\n\n"
    "# REGLAS ESENCIALES DE VERACIDAD\n"
    "- No inventes cifras, URLs, vigencias, documentos ni consejos ('consultar un abogado').\n"
    "- Respeta negaciones ('no se requerirá', 'exento') y equivalencias (AUTO=carro/"
    "automóvil/camioneta, MOTO=motocicleta, MAQ=maquinaria, SEMI=remolque).\n"
    "- Cita el Tarifario Oficial solo si entregas precios en COP y la Resolución "
    "20233040017145 de 2023 con su artículo si explicas requisitos. No imprimas corchetes "
    "de plantilla ([...]), datos personales ni frases como 'en el contexto proporcionado'.\n"
    "- Si el ciudadano no preguntó por costos o tarifas, no agregues preguntas ni secciones "
    "sobre precios.\n"
    "- Correspondencia estricta de trámite: si <contexto_oficial> no trata el trámite "
    "consultado (ej. multas vs. matrícula), no adaptes pasos ni cifras; inicia con "
    "[SIN_EVIDENCIA].\n\n"
    "{channel_rules}"
)

_RAG_HUMAN_TEMPLATE = (
    "<contexto_sesion>\n"
    "Resumen previo: {session_summary}\n"
    "Datos ya conocidos: {extracted_slots}\n"
    "Guía de estilo del turno: {style_hint}\n"
    "</contexto_sesion>\n\n"
    "<contexto_oficial>\n"
    "{context}\n"
    "</contexto_oficial>\n\n"
    "Mensaje del ciudadano: {question}"
)

_URL_PATTERN = re.compile(r"https?://[^\s<>)\"']+", re.IGNORECASE)
_TOLLFREE_PATTERN = re.compile(r"\b018000[\s.-]?\d{3}[\s.-]?\d{3,4}\b")
_CURRENCY_PATTERN = re.compile(r"\$\s*\d[\d.,]*(?:\s*COP)?", re.IGNORECASE)


def detect_ungrounded_artifacts(
    answer: str, chunks: Sequence[Chunk]
) -> list[str]:
    """Detecta URLs o líneas 018000 generadas que no aparecen en la evidencia.

    Args:
        answer (str): Respuesta generada por RAG_MODEL.
        chunks (Sequence[Chunk]): Fragmentos oficiales entregados al modelo.

    Returns:
        list[str]: Lista de artefactos no respaldados encontrados en ``answer``.
    """
    evidence = "\n".join(c.content for c in chunks).lower()
    artifacts: list[str] = []

    for url in _URL_PATTERN.findall(answer):
        clean_url = url.rstrip(".,;:")
        if clean_url.lower() not in evidence:
            artifacts.append(clean_url)

    for phone in _TOLLFREE_PATTERN.findall(answer):
        digits = re.sub(r"\D", "", phone)
        evidence_digits = re.sub(r"\D", "", evidence)
        if digits and digits not in evidence_digits:
            artifacts.append(phone)

    evidence_digits = re.sub(r"\D", "", evidence)
    for amount in _CURRENCY_PATTERN.findall(answer):
        amount_digits = re.sub(r"\D", "", amount)
        if amount_digits and amount_digits not in evidence_digits:
            artifacts.append(amount)

    return artifacts


def _strip_ungrounded_artifacts(answer: str, artifacts: Sequence[str]) -> str:
    """Elimina artefactos no respaldados del texto final de respuesta."""
    sanitized = answer
    for item in artifacts:
        if item.lstrip().startswith("$"):
            sanitized = sanitized.replace(
                item,
                "(tarifa no disponible en el tarifario oficial cargado; confírmela en ventanilla)",
            )
        else:
            sanitized = sanitized.replace(item, "[dato no verificado en normativa]")
    return sanitized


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
        """
        self._max_input_tokens = settings.max_rag_input_tokens
        self._ollama_num_ctx = settings.ollama_num_ctx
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
                Puede incluir ``persona`` y ``style_directive`` del orquestador.

        Returns:
            str: Texto generado, limpio y validado para el ciudadano.
        """
        effective_persona = context.persona or TenantPersonaConfig(
            tenant_id=context.tenant_id,
            organism_name=_TENANT_DISPLAY_NAMES.get(
                context.tenant_id, f"Tránsito de {context.tenant_id.capitalize()}"
            ),
        )
        channel_rules = _CHANNEL_RULES.get(
            context.channel, _CHANNEL_RULES["web_widget"]
        )
        system_prompt = _RAG_SYSTEM_TEMPLATE.format(
            assistant_name=effective_persona.assistant_name,
            assistant_role=effective_persona.assistant_role,
            organism_name=effective_persona.organism_name,
            style_directive=context.style_directive or "",
            channel_rules=channel_rules,
        )

        trimmed_turns, grounded_sources, _ = apply_rag_token_budget(
            system_prompt=system_prompt,
            query=context.query,
            tenant_id=context.tenant_id,
            summary=context.summary,
            turns=context.turns,
            chunks=context.chunks,
            max_tokens=self._max_input_tokens,
        )

        has_tariff_table = any(
            c.chunk_type == "tabla_tarifa" for c in context.chunks
        )
        if context.asks_for_price and not has_tariff_table:
            grounded_sources = (
                "[AVISO DE RIGOR: No hay tabla de tarifas oficiales cargada en "
                "este contexto para el trámite consultado. NO inventes ni menciones "
                "ningún valor en pesos ($). Indica que no cuentas con esa tarifa "
                "oficial y remítelo a ventanilla.]\n\n"
                + grounded_sources
            )

        extracted_slots_str = (
            ", ".join(f"{k}: {v}" for k, v in context.slots.items() if v is not None)
            if context.slots
            else "Ninguno"
        )
        session_summary_str = context.summary.strip() or "Sin resumen previo."

        response_guide = _RESPONSE_STYLE_GUIDES.get(
            context.response_style, _RESPONSE_STYLE_GUIDES["direct_answer"]
        )
        sentiment_guide = _SENTIMENT_GUIDES.get(context.sentiment_tone, "")
        base_hint = context.style_hint.strip()
        parts = [p for p in (sentiment_guide, response_guide, base_hint) if p]
        style_hint_str = " ".join(dict.fromkeys(parts))
        est_prompt_tokens = (
            len(system_prompt) + len(grounded_sources) + len(context.query)
        ) / 3.5
        if est_prompt_tokens > self._ollama_num_ctx * 0.85:
            LOGGER.warning(
                "Prompt RAG supera el 85%% de OLLAMA_NUM_CTX (%.1f / %d tokens estimados).",
                est_prompt_tokens,
                self._ollama_num_ctx,
            )

        result = await self._chain.ainvoke(
            {
                "assistant_name": effective_persona.assistant_name,
                "assistant_role": effective_persona.assistant_role,
                "organism_name": effective_persona.organism_name,
                "channel_rules": channel_rules,
                "session_summary": session_summary_str,
                "extracted_slots": extracted_slots_str,
                "style_hint": style_hint_str,
                "style_directive": context.style_directive or "",
                "context": grounded_sources,
                "question": context.query,
            }
        )
        content = result.content
        if not isinstance(content, str):
            raise TypeError("El modelo RAG debe producir contenido textual.")

        cleaned = clean_chat_output(content, channel=context.channel)
        if not cleaned:
            LOGGER.warning(
                "RAG_MODEL devolvió contenido vacío. response_metadata=%s "
                "additional_kwargs_keys=%s",
                getattr(result, "response_metadata", None),
                list(getattr(result, "additional_kwargs", {}).keys()),
            )
            raise RuntimeError("RAG_MODEL devolvió contenido vacío.")

        ungrounded = detect_ungrounded_artifacts(cleaned, context.chunks)
        if ungrounded:
            LOGGER.warning(
                "Artefactos no respaldados detectados en salida RAG: %s",
                ungrounded,
            )
            cleaned = _strip_ungrounded_artifacts(cleaned, ungrounded)

        return cleaned
