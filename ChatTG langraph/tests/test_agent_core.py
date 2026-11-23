import os
import unittest
from unittest.mock import Mock, patch

from core.agent_core import AgentService


class AgentServiceConfigurationTests(unittest.TestCase):
    def test_reports_configured_nvidia_model(self):
        with (
            patch.dict(
                os.environ,
                {
                    "LLM_PROVIDER": "nvidia",
                    "NVIDIA_MODEL": "nvidia/nemotron-3.5-lightning-30b-a3b",
                },
            ),
            patch("core.agent_core.construir_grafo", return_value=Mock()),
        ):
            service = AgentService()

        self.assertEqual(service.proveedor, "nvidia")
        self.assertEqual(
            service.modelo,
            "nvidia/nemotron-3.5-lightning-30b-a3b",
        )


if __name__ == "__main__":
    unittest.main()
