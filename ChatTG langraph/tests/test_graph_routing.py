import os
import unittest
from unittest.mock import patch

from core.graph import (
    clasificar_categoria_directa,
    nodo_analisis,
    nodo_documentos,
    nodo_reporte,
)


class GraphRoutingTests(unittest.TestCase):
    def test_tarifas_question_is_routed_to_analisis_without_an_llm_call(self):
        self.assertEqual(clasificar_categoria_directa("¿Cuánto cuesta el traspaso?"), "analisis")
        self.assertEqual(clasificar_categoria_directa("tarifa de renovacion de licencia"), "analisis")
        self.assertEqual(clasificar_categoria_directa("cuanto vale el traspaso de una moto"), "analisis")

    def test_requirements_and_normative_routed_to_documentos(self):
        self.assertEqual(
            clasificar_categoria_directa("¿Cuáles son los requisitos de la Resolución 12379?"),
            "documentos",
        )
        self.assertEqual(
            clasificar_categoria_directa("¿Qué documentos piden para el traspaso?"),
            "documentos",
        )
        self.assertEqual(
            clasificar_categoria_directa("¿Cómo tramito el SOAT y la tecnomecánica?"),
            "documentos",
        )
        self.assertEqual(
            clasificar_categoria_directa("¿Cómo consulto mis multas en el SIMIT?"),
            "documentos",
        )

    def test_report_queries_routed_to_reporte(self):
        self.assertEqual(
            clasificar_categoria_directa("Genera un reporte de liquidación de traspaso"),
            "reporte",
        )
        self.assertEqual(
            clasificar_categoria_directa("Necesito un informe del trámite"),
            "reporte",
        )

    def test_direct_tarifa_answer_in_nodo_analisis(self):
        result = nodo_analisis({
            "entrada_usuario": "¿Cuánto cuesta el traspaso de un carro?",
            "historial": [],
            "categoria": "analisis",
            "respuesta_final": "",
            "fuentes": [],
        })
        self.assertIn("285.000 COP", result["respuesta_final"])

    def test_direct_requisitos_answer_in_nodo_documentos(self):
        result = nodo_documentos({
            "entrada_usuario": "¿Cuáles son los requisitos para un traspaso?",
            "historial": [],
            "categoria": "documentos",
            "respuesta_final": "",
            "fuentes": [],
        })
        self.assertIn("Resolución 12379 de 2012", result["respuesta_final"])
        self.assertIn("SOAT", result["respuesta_final"])

    def test_report_uses_nvidia_structured_model_when_nvidia_is_selected(self):
        state = {
            "entrada_usuario": "Genera un reporte de liquidación de traspaso",
            "historial": [],
            "categoria": "reporte",
            "respuesta_final": "",
            "fuentes": [],
        }
        with (
            patch.dict(
                os.environ,
                {
                    "LLM_PROVIDER": "nvidia",
                    "NVIDIA_MODEL_ESTRUCTURADO": "nvidia/test-model",
                },
            ),
            patch("core.graph.crear_llm") as crear_llm,
        ):
            nodo_reporte(state)

        crear_llm.assert_called_once_with(
            temperature=0.2,
            modelo="nvidia/test-model",
        )


if __name__ == "__main__":
    unittest.main()
