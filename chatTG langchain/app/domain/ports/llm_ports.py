"""Contratos para clasificación, generación RAG y resumen de memoria.

Agrupa los puertos relacionados con modelos de lenguaje manteniendo interfaces
pequeñas (ISP). Las implementaciones concretas pueden usar LangChain de forma
modular solo para abstracción de proveedores y salidas estructuradas.
"""

from typing import Protocol

from app.domain.entities.chat import SessionMemory
from app.domain.schemas.chat import AnswerContext, QueryClassification


class QueryClassifierPort(Protocol):
    """Contrato para clasificar intención, dominio y señales de riesgo.

    Responsabilidad única (SRP): transformar una consulta sanitizada y su
    contexto en una clasificación estructurada sin ejecutar lógica de negocio.

    Attributes:
        None: La interfaz no impone estado interno.
    """

    async def classify(self, query: str, memory: SessionMemory) -> QueryClassification:
        """Clasifica una consulta ciudadana en el contexto de una sesión.

        Args:
            query (str): Consulta ya sanitizada.
            memory (SessionMemory): Memoria híbrida de la sesión (ventana,
                slots y resumen).

        Returns:
            QueryClassification: Resultado tipado con dominio, trámite, slots y
            señales de aclaración o bloqueo.

        Raises:
            RuntimeError: Si el proveedor de clasificación no puede responder.

        Example:
            >>> await classifier.classify("requisitos traspaso", memory)
        """
        ...


class AnswerGeneratorPort(Protocol):
    """Contrato para generar respuestas fundamentadas en evidencia oficial.

    Responsabilidad única (SRP): redactar respuestas usando exclusivamente el
    contexto recuperado, sin realizar recuperación ni control de flujo.

    Attributes:
        None: La interfaz no impone estado interno.
    """

    async def generate(self, context: AnswerContext) -> str:
        """Genera una respuesta ciudadana basada en fragmentos oficiales.

        Args:
            context (AnswerContext): Consulta, fragmentos recuperados, historial
                y resumen de sesión. Incluye ``persona`` y ``style_directive``
                cuando el orquestador los proporciona.

        Returns:
            str: Respuesta en español lista para ser sanitizada y entregada.

        Raises:
            RuntimeError: Si el proveedor de generación no puede responder.

        Example:
            >>> await generator.generate(context)
        """
        ...


class MemorySummarizerPort(Protocol):
    """Contrato para resumir la conversación de forma asíncrona.

    Responsabilidad única (SRP): producir un resumen breve para la Capa 3 de
    memoria sin bloquear la respuesta al ciudadano.

    Attributes:
        None: La interfaz no impone estado interno.
    """

    async def summarize(self, memory: SessionMemory) -> str:
        """Genera un resumen compacto de la memoria de sesión.

        Args:
            memory (SessionMemory): Estado actual de la sesión con historial
                sanitizado, slots y resumen previo.

        Returns:
            str: Resumen breve sin datos personales innecesarios.

        Raises:
            RuntimeError: Si el proveedor de resumen no puede responder.

        Example:
            >>> await summarizer.summarize(memory)
        """
        ...