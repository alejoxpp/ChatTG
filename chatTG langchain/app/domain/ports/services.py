"""Módulo de compatibilidad que reexporta puertos segregados del dominio.

Se conserva para no romper importaciones existentes mientras la base de código
migra a los módulos específicos por responsabilidad: ``pii_sanitizer``,
``llm_ports``, ``retriever_port`` y ``memory_port``.
"""

from app.domain.ports.llm_ports import (
    AnswerGeneratorPort,
    MemorySummarizerPort,
    QueryClassifierPort,
)
from app.domain.ports.memory_port import SessionMemoryPort
from app.domain.ports.pii_sanitizer import PIISanitizerPort
from app.domain.ports.retriever_port import (
    HybridRetrieverPort,
    QueryEmbeddingPort,
    RerankerPort,
)

__all__ = [
    "AnswerGeneratorPort",
    "HybridRetrieverPort",
    "MemorySummarizerPort",
    "PIISanitizerPort",
    "QueryClassifierPort",
    "QueryEmbeddingPort",
    "RerankerPort",
    "SessionMemoryPort",
]
