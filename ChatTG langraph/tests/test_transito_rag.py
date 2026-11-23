import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import tests._langchain_stubs  # noqa: F401
from core.rag import Document, MotorRAG, palabras_clave


class TransitoRagTests(unittest.TestCase):
    def test_search_normalizes_transit_keywords(self):
        keywords = palabras_clave("¿Cómo hago los traspasos de motos y el pase?")
        self.assertIn("traspaso", keywords)
        self.assertIn("motocicleta", keywords)
        self.assertIn("licencia", keywords)

    def test_search_finds_resolucion_12379_article_12(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            documents_dir = Path(temporary_directory)
            (documents_dir / "resolucion.txt").write_text(
                "=== RESOLUCIÓN 12379 DE 2012 ===\n"
                "Artículo 12. Traspaso de propiedad de vehículos automotores. "
                "Para efectuar el traspaso se requiere Formulario Único Nacional, "
                "contrato de compraventa con improntas, SOAT y revisión técnico-mecánica vigente.\n",
                encoding="utf-8",
            )

            with patch("core.rag.DOCUMENTOS_DIR", documents_dir), patch("builtins.print"):
                motor = MotorRAG()

        contexto, fuentes = motor.buscar("Requisitos para traspaso según Resolución 12379")

        self.assertIn("Artículo 12", contexto)
        self.assertIn("Formulario Único Nacional", contexto)
        self.assertEqual(fuentes, ["resolucion.txt (pág. 0)"])

    def test_search_ranks_specific_tramite_over_generic_mentions(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            documents_dir = Path(temporary_directory)
            (documents_dir / "tarifas.txt").write_text(
                "Normas generales de tránsito municipal.\n"
                + ("texto administrativo " * 60)
                + "\n"
                "=== TARIFAS TRASPASO GIRÓN ===\n"
                "Traspaso de vehículo particular automóvil: $285.000 COP.\n"
                "Traspaso de motocicleta: $198.000 COP.\n",
                encoding="utf-8",
            )

            with patch("core.rag.DOCUMENTOS_DIR", documents_dir), patch("builtins.print"):
                motor = MotorRAG()

        contexto, _ = motor.buscar("tarifa traspaso moto")

        self.assertIn("Traspaso de motocicleta", contexto)


if __name__ == "__main__":
    unittest.main()
