"""Adaptadores Ollama para modelos de chat y embeddings locales (Open/Closed y DIP)."""

from typing import Any, cast

from langchain_core.language_models.chat_models import BaseChatModel

from app.core.config import get_settings
from app.core.exceptions import ConfigurationError
from app.domain.ports.retriever_port import QueryEmbeddingPort


def _parse_keep_alive_seconds(value: str | int) -> int:
    """Convierte ``OLLAMA_KEEP_ALIVE`` (ej. ``'15m'``, ``'900'``) a segundos enteros."""
    if isinstance(value, int):
        return value
    raw = str(value).strip().lower()
    if raw.endswith("m") and raw[:-1].isdigit():
        return int(raw[:-1]) * 60
    if raw.endswith("h") and raw[:-1].isdigit():
        return int(raw[:-1]) * 3600
    if raw.endswith("s") and raw[:-1].isdigit():
        return int(raw[:-1])
    return int(raw)


def create_ollama_chat_model(model_name: str) -> BaseChatModel:
    """Construye un modelo ``ChatOllama`` compatible con ``langchain-core``.

    Args:
        model_name (str): Identificador del modelo en Ollama (ej. ``llama3.1:8b``).

    Returns:
        BaseChatModel: Instancia configurada con ``num_ctx``, temperatura y timeout.

    Raises:
        ConfigurationError: Si ``langchain-ollama`` no está instalado.
    """
    try:
        from langchain_ollama import ChatOllama
    except ImportError as exc:
        raise ConfigurationError(
            "Instale 'langchain-ollama' para usar el proveedor Ollama."
        ) from exc

    settings = get_settings()
    num_predict = (
        settings.fast_model_max_tokens
        if model_name == settings.fast_model
        else settings.rag_max_tokens
    )
    return ChatOllama(
        model=model_name,
        base_url=settings.ollama_base_url,
        num_ctx=settings.ollama_num_ctx,
        temperature=settings.rag_temperature,
        num_predict=num_predict,
        client_kwargs={"timeout": settings.ollama_timeout_seconds},
        keep_alive=settings.ollama_keep_alive,
    )


class OllamaEmbeddingAdapter(QueryEmbeddingPort):
    """Adapta embeddings locales de Ollama (ej. ``bge-m3``, 1024d) para pgvector."""

    def __init__(self, client: Any) -> None:
        """Inicializa el adaptador con el cliente de ``OllamaEmbeddings``."""
        self._client = client

    async def embed_query(self, query: str) -> list[float]:
        """Genera el embedding de una consulta ciudadana."""
        vector = await self._client.aembed_query(query)
        return cast(list[float], vector)

    async def embed_documents(self, documents: list[str]) -> list[list[float]]:
        """Genera embeddings por lote para fragmentos normativos."""
        vectors = await self._client.aembed_documents(documents)
        return cast(list[list[float]], vectors)


def create_ollama_embedding_provider() -> OllamaEmbeddingAdapter:
    """Construye el proveedor de embeddings local usando ``EMBEDDING_MODEL``."""
    try:
        from langchain_ollama import OllamaEmbeddings
    except ImportError as exc:
        raise ConfigurationError(
            "Instale 'langchain-ollama' para usar embeddings de Ollama."
        ) from exc

    settings = get_settings()
    client = OllamaEmbeddings(
        model=settings.embedding_model,
        base_url=settings.ollama_base_url,
        keep_alive=_parse_keep_alive_seconds(settings.ollama_keep_alive),
    )
    return OllamaEmbeddingAdapter(client)
