"""Fábricas vendor-agnostic para modelos de chat y proveedores de embeddings.

Permite desacoplar el núcleo del Proyecto GN de proveedores concretos usando
rutas importables configuradas por entorno. Solo depende de ``langchain-core``
para la abstracción de modelos de chat.
"""

import importlib
from collections.abc import Callable
from typing import cast

from langchain_core.language_models.chat_models import BaseChatModel

from app.core.exceptions import ConfigurationError
from app.domain.ports.retriever_port import QueryEmbeddingPort


def create_chat_model(model_name: str, factory_path: str) -> BaseChatModel:
    """Crea un modelo de chat mediante una fábrica externa configurable.

    Args:
        model_name (str): Identificador del modelo (FAST_MODEL o RAG_MODEL).
        factory_path (str): Ruta importable ``paquete.modulo:funcion``.

    Returns:
        BaseChatModel: Instancia compatible con ``langchain_core``.

    Raises:
        ConfigurationError: Si la fábrica no es válida o no devuelve un
            ``BaseChatModel``.

    Example:
        >>> create_chat_model("provider:model-fast", "mi_pkg.llm:crear")
    """
    factory = _load_factory(factory_path)
    model = factory(model_name)
    if not isinstance(model, BaseChatModel):
        raise ConfigurationError("La fábrica configurada no devolvió un BaseChatModel.")
    return model


def create_embedding_provider(factory_path: str) -> QueryEmbeddingPort:
    """Carga el proveedor de embeddings indicado por configuración.

    Args:
        factory_path (str): Ruta importable ``paquete.modulo:funcion`` sin
            argumentos que retorne un objeto con ``embed_query``.

    Returns:
        QueryEmbeddingPort: Adaptador compatible con el contrato de embeddings.

    Raises:
        ConfigurationError: Si la fábrica es inválida o el proveedor no cumple
            el contrato esperado.

    Example:
        >>> create_embedding_provider("mi_pkg.embeddings:crear")
    """
    provider = _load_factory(factory_path)()
    if not callable(getattr(provider, "embed_query", None)):
        raise ConfigurationError("La fábrica de embeddings no cumple QueryEmbeddingPort.")
    return cast(QueryEmbeddingPort, provider)


def _load_factory(factory_path: str) -> Callable[..., object]:
    """Importa una fábrica indicada como ``paquete.modulo:funcion``.

    Args:
        factory_path (str): Ruta de importación configurada por despliegue.

    Returns:
        Callable[..., object]: Función de fábrica importada.

    Raises:
        ConfigurationError: Si la ruta falta, tiene formato inválido o no
            apunta a un callable.

    Example:
        >>> _load_factory("mi_pkg.modulo:crear")
    """
    if not factory_path or ":" not in factory_path:
        raise ConfigurationError(
            "Configure LLM_FACTORY/EMBEDDING_FACTORY como 'paquete.modulo:funcion'."
        )
    module_name, function_name = factory_path.split(":", maxsplit=1)
    module = importlib.import_module(module_name)
    factory = getattr(module, function_name, None)
    if not callable(factory):
        raise ConfigurationError(f"La fábrica configurada no es invocable: {factory_path}.")
    return cast(Callable[..., object], factory)
