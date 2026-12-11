"""Adaptadores NVIDIA para los puertos de modelos y embeddings del dominio."""

from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_nvidia_ai_endpoints import ChatNVIDIA, NVIDIAEmbeddings

from app.core.config import get_settings
from app.core.exceptions import ConfigurationError
from app.domain.ports.retriever_port import EMBEDDING_DIMENSION, QueryEmbeddingPort


def _get_api_key() -> str:
    api_key = get_settings().nvidia_api_key.get_secret_value().strip()
    if not api_key.startswith("nvapi-"):
        raise ConfigurationError(
            "Configure una NVIDIA_API_KEY válida del API Catalog (prefijo 'nvapi-')."
        )
    return api_key


def create_nvidia_chat_model(model_name: str) -> BaseChatModel:
    """Construye un modelo NVIDIA compatible con LangChain."""
    settings = get_settings()
    kwargs: dict[str, Any] = {
        "model": model_name,
        "api_key": _get_api_key(),
        "temperature": 0.0,
        "max_tokens": 4096,
        "timeout": settings.llm_timeout_seconds,
        "chat_template_kwargs": {"enable_thinking": False},
        "usage_telemetry_enabled": False,
    }
    if "nemotron" in model_name.lower():
        kwargs["extra_body"] = {
            "chat_template_kwargs": {"force_nonempty_content": True}
        }
    return ChatNVIDIA(**kwargs)


class NvidiaEmbeddingAdapter(QueryEmbeddingPort):
    """Adapta embeddings NVIDIA asíncronos para consultas e ingesta."""

    def __init__(self, client: NVIDIAEmbeddings) -> None:
        self._client = client

    async def embed_query(self, query: str) -> list[float]:
        return await self._client.aembed_query(query)

    async def embed_documents(self, documents: list[str]) -> list[list[float]]:
        return await self._client.aembed_documents(documents)


def create_nvidia_embedding_provider() -> NvidiaEmbeddingAdapter:
    """Construye embeddings Nemotron 3.5 multilingües de 1024 dimensiones."""
    settings = get_settings()
    client = NVIDIAEmbeddings(
        model=settings.embedding_model,
        dimensions=EMBEDDING_DIMENSION,
        api_key=_get_api_key(),
        usage_telemetry_enabled=False,
    )
    return NvidiaEmbeddingAdapter(client)
