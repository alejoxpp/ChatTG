"""Resumen asíncrono de sesión con FAST_MODEL para la Capa 3 de memoria.

Implementa el puerto ``MemorySummarizerPort`` usando langchain-core de forma
modular: solo para formatear el prompt y abstraer el proveedor. La decisión
de cuándo invocar el resumen reside en el endpoint (BackgroundTasks).
"""

from langchain_core.prompts import ChatPromptTemplate

from app.core.config import Settings
from app.domain.entities.chat import SessionMemory
from app.infrastructure.ai.langchain_factory import create_chat_model


class LangChainMemorySummarizer:
    """Genera resúmenes compactos de sesión con el modelo rápido (FAST_MODEL).

    Usada exclusivamente por ``BackgroundTasks`` del endpoint, no bloquea la
    respuesta al ciudadano. Aplica el principio SRP: solo resume, no clasifica
    ni genera respuestas normativas.

    Attributes:
        _chain: Cadena LangChain (prompt + FAST_MODEL) para resumen textual.
    """

    def __init__(self, settings: Settings) -> None:
        """Construye la cadena de resumen con el modelo rápido configurado.

        Args:
            settings (Settings): Configuración con ``fast_model`` y ``llm_factory``.

        Returns:
            None: Inicializa la cadena de resumen.

        Raises:
            ConfigurationError: Si la fábrica de LLM no está configurada.

        Example:
            >>> LangChainMemorySummarizer(get_settings())
        """
        model = create_chat_model(settings.fast_model, settings.llm_factory)
        self._chain = ChatPromptTemplate.from_messages(
            [
                (
                    "system",
                    "Resume en español el contexto de una conversación de tránsito. "
                    "Conserva únicamente trámite, tipo de vehículo y datos útiles para "
                    "continuar. No incluyas PII ni datos que no estén en el historial.",
                ),
                ("human", "Resumen anterior: {summary}\nHistorial: {history}"),
            ]
        ) | model

    async def summarize(self, memory: SessionMemory) -> str:
        """Genera un resumen compacto de la sesión actual.

        Args:
            memory (SessionMemory): Estado de sesión con historial sanitizado,
                slots y resumen previo de la Capa 3.

        Returns:
            str: Resumen textual breve sin datos personales innecesarios.

        Raises:
            TypeError: Si el modelo no produce contenido textual.
            RuntimeError: Si el proveedor de LLM no está disponible.

        Example:
            >>> await summarizer.summarize(memory)
            'Usuario consulta requisitos de traspaso de automóvil en Girón.'
        """
        result = await self._chain.ainvoke(
            {
                "summary": memory.summary,
                "history": "\n".join(f"{turn.role}: {turn.content}" for turn in memory.turns),
            }
        )
        if not isinstance(result.content, str):
            raise TypeError("El modelo de resumen debe producir texto.")
        return result.content
