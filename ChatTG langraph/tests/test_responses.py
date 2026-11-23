import unittest

from core.responses import limpiar_respuesta


class ResponseTests(unittest.TestCase):
    def test_preserves_all_answer_paragraphs(self):
        texto = "Respuesta principal.\n\nDetalle necesario."

        self.assertEqual(limpiar_respuesta(texto), texto)

    def test_removes_only_explicit_thinking_block(self):
        texto = "<think>razonamiento interno</think>\nRespuesta final."

        self.assertEqual(limpiar_respuesta(texto), "Respuesta final.")


if __name__ == "__main__":
    unittest.main()
