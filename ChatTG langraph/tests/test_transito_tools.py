import unittest
import tests._langchain_stubs  # noqa: F401
from core import tools as transito_tools


def call_tool(name: str, **kwargs) -> str:
    selected_tool = getattr(transito_tools, name)
    if hasattr(selected_tool, "invoke"):
        return selected_tool.invoke(kwargs)
    return selected_tool(**kwargs)


class TransitoToolsTests(unittest.TestCase):
    def test_liquidar_tramite_traspaso_automovil(self):
        response = call_tool("liquidar_tramite", tramite="traspaso", tipo_vehiculo="automovil")
        self.assertIn("285.000 COP", response)

    def test_liquidar_tramite_traspaso_moto(self):
        response = call_tool("liquidar_tramite", tramite="traspaso", tipo_vehiculo="moto")
        self.assertIn("198.000 COP", response)

    def test_consultar_requisitos_traspaso(self):
        response = call_tool("consultar_requisitos", tramite="traspaso")
        self.assertIn("Resolución 12379 de 2012, Artículo 12", response)
        self.assertIn("SOAT", response)
        self.assertIn("SIMIT", response)

    def test_consultar_requisitos_licencia(self):
        response = call_tool("consultar_requisitos", tramite="licencia")
        self.assertIn("Resolución 12379 de 2012", response)
        self.assertIn("CRC", response)
        self.assertIn("RUNT", response)

    def test_analizar_tramites_resumen(self):
        response = call_tool("analizar_tramites")
        self.assertIn("Tránsito de Girón", response)
        self.assertIn("Traspaso", response)

    def test_calculadora_tool(self):
        response = call_tool("calculadora", expresion="285000 + 198000")
        self.assertIn("483000", response)


if __name__ == "__main__":
    unittest.main()
