import os
import sys
import types
import unittest
from unittest.mock import Mock, patch

from s6_llm_factory import crear_llm


class LLMFactoryTests(unittest.TestCase):
    def test_creates_groq_chat_model_when_groq_is_selected(self):
        model = Mock()
        constructor = Mock(return_value=model)
        groq_module = types.ModuleType("langchain_groq")
        groq_module.ChatGroq = constructor

        with (
            patch.dict(
                os.environ,
                {
                    "LLM_PROVIDER": "groq",
                    "GROQ_API_KEY": "gsk-test-key",
                    "GROQ_MODEL": "groq/test-model",
                },
            ),
            patch.dict(sys.modules, {"langchain_groq": groq_module}),
        ):
            result = crear_llm(temperature=0.1, max_tokens=200)

        self.assertIs(result, model)
        constructor.assert_called_once_with(
            api_key="gsk-test-key",
            model="groq/test-model",
            temperature=0.1,
            max_tokens=200,
        )

    def test_creates_nvidia_chat_model_with_configured_model(self):
        model = Mock()
        constructor = Mock(return_value=model)
        nvidia_module = types.ModuleType("langchain_nvidia_ai_endpoints")
        nvidia_module.ChatNVIDIA = constructor

        with (
            patch.dict(
                os.environ,
                {
                    "LLM_PROVIDER": "nvidia",
                    "NVIDIA_API_KEY": "nvapi-test-key",
                    "NVIDIA_MODEL": "nvidia/test-model",
                },
            ),
            patch.dict(sys.modules, {"langchain_nvidia_ai_endpoints": nvidia_module}),
        ):
            result = crear_llm(temperature=0.2, max_tokens=300)

        self.assertIs(result, model)
        constructor.assert_called_once_with(
            api_key="nvapi-test-key",
            model="nvidia/test-model",
            temperature=0.2,
            max_completion_tokens=300,
            usage_telemetry_enabled=False,
        )

    def test_requires_nvidia_api_key(self):
        with (
            patch.dict(os.environ, {"LLM_PROVIDER": "nvidia", "NVIDIA_API_KEY": ""}),
            self.assertRaisesRegex(RuntimeError, "NVIDIA_API_KEY"),
        ):
            crear_llm()

    def test_rejects_unknown_provider(self):
        with (
            patch.dict(os.environ, {"LLM_PROVIDER": "unknown-provider"}),
            self.assertRaisesRegex(ValueError, "LLM_PROVIDER"),
        ):
            crear_llm()


if __name__ == "__main__":
    unittest.main()
