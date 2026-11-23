from unittest.mock import patch

import pytest
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

from app.core.config import Settings
from app.domain.entities.chat import SessionMemory
from app.domain.schemas.chat import QueryClassification
from app.infrastructure.ai.langchain_classifier import LangChainQueryClassifier


@pytest.mark.asyncio
async def test_classifier_parses_json_without_provider_structured_output() -> None:
    model = RunnableLambda(
        lambda _: AIMessage(
            content=(
                '{"in_domain":true,"prompt_injection":false,'
                '"needs_clarification":false,"tramite":"traspaso",'
                '"slots":{"tipo_vehiculo":"automovil"},'
                '"rewritten_query":"requisitos para traspaso de automóvil"}'
            )
        )
    )
    settings = Settings(_env_file=None, fast_model="test-model", llm_factory="unused")

    with patch(
        "app.infrastructure.ai.langchain_classifier.create_chat_model",
        return_value=model,
    ):
        classifier = LangChainQueryClassifier(settings)

    result = await classifier.classify(
        "requisitos para traspaso de automóvil",
        SessionMemory(session_id="test-session", tenant_id="giron"),
    )

    assert isinstance(result, QueryClassification)
    assert result.tramite == "traspaso"
    assert result.slots == {"tipo_vehiculo": "automovil"}
