from unittest.mock import AsyncMock, Mock

import pytest
from pydantic import SecretStr

import app.infrastructure.ai.nvidia_factory as nvidia_factory
from app.core.config import Settings
from app.core.exceptions import ConfigurationError


def test_chat_factory_uses_configured_model_and_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        nvidia_factory,
        "get_settings",
        Mock(return_value=Settings(_env_file=None, nvidia_api_key=SecretStr("nvapi-test-key"))),
    )
    chat_model = Mock()
    constructor = Mock(return_value=chat_model)
    monkeypatch.setattr(nvidia_factory, "ChatNVIDIA", constructor)

    result = nvidia_factory.create_nvidia_chat_model("nvidia/test-model")

    constructor.assert_called_once_with(
        model="nvidia/test-model",
        api_key="nvapi-test-key",
        temperature=0.0,
        max_tokens=4096,
        timeout=180.0,
        chat_template_kwargs={"enable_thinking": False},
        usage_telemetry_enabled=False,
    )
    assert result is chat_model


@pytest.mark.asyncio
async def test_embedding_factory_adapts_async_1024_dimension_query(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        nvidia_factory,
        "get_settings",
        Mock(return_value=Settings(_env_file=None, nvidia_api_key=SecretStr("nvapi-test-key"))),
    )
    vector = [0.25] * 1024
    client = Mock()
    client.aembed_query = AsyncMock(return_value=vector)
    client.aembed_documents = AsyncMock(return_value=[vector])
    constructor = Mock(return_value=client)
    monkeypatch.setattr(nvidia_factory, "NVIDIAEmbeddings", constructor)

    provider = nvidia_factory.create_nvidia_embedding_provider()

    constructor.assert_called_once_with(
        model="nvidia/nemotron-3.5-embed-1b",
        dimensions=1024,
        api_key="nvapi-test-key",
        usage_telemetry_enabled=False,
    )
    assert await provider.embed_query("consulta de prueba") == vector
    assert await provider.embed_documents(["fragmento"]) == [vector]


def test_chat_factory_requires_nvidia_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        nvidia_factory,
        "get_settings",
        Mock(return_value=Settings(_env_file=None, nvidia_api_key=SecretStr(""))),
    )

    with pytest.raises(ConfigurationError, match="NVIDIA_API_KEY"):
        nvidia_factory.create_nvidia_chat_model("nvidia/test-model")
