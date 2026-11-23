import unittest
from core.transito_specs import (
    detectar_tramite,
    detectar_tipo_vehiculo,
    responder_consulta_tarifa,
    responder_consulta_requisitos,
    responder_consulta_tramite,
)


class TransitoSpecsTests(unittest.TestCase):
    def test_answers_traspaso_carro_exact_fee(self):
        respuesta = responder_consulta_tarifa("¿Cuánto cuesta el traspaso de un carro en Girón?")
        self.assertIsNotNone(respuesta)
        self.assertIn("285.000 COP", respuesta[0])
        self.assertIn("01_tramites_tarifas_giron.txt", respuesta[1][0])

    def test_answers_traspaso_moto_exact_fee(self):
        respuesta = responder_consulta_tarifa("¿Cuál es la tarifa de traspaso de una moto?")
        self.assertIsNotNone(respuesta)
        self.assertIn("198.000 COP", respuesta[0])

    def test_answers_traspaso_publico_exact_fee(self):
        respuesta = responder_consulta_tarifa("¿Cuánto vale el traspaso de servicio público taxi?")
        self.assertIsNotNone(respuesta)
        self.assertIn("310.000 COP", respuesta[0])

    def test_answers_licencia_expedicion_tarifa(self):
        respuesta = responder_consulta_tarifa("¿Cuánto cuesta la expedición de la licencia de carro?")
        self.assertIsNotNone(respuesta)
        self.assertIn("165.000 COP", respuesta[0])

    def test_answers_licencia_renovacion_tarifa(self):
        respuesta = responder_consulta_tarifa("¿Cuánto cuesta renovar la licencia de conduccion?")
        self.assertIsNotNone(respuesta)
        self.assertIn("110.000 COP", respuesta[0])

    def test_answers_duplicado_tarjeta_tarifa(self):
        respuesta = responder_consulta_tarifa("¿Cuánto cuesta el duplicado de la tarjeta de propiedad?")
        self.assertIsNotNone(respuesta)
        self.assertIn("120.000 COP", respuesta[0])

    def test_answers_duplicado_licencia_tarifa(self):
        respuesta = responder_consulta_tarifa("¿Cuánto cuesta el duplicado de la licencia de conduccion?")
        self.assertIsNotNone(respuesta)
        self.assertIn("95.000 COP", respuesta[0])

    def test_answers_traspaso_requisitos(self):
        respuesta = responder_consulta_requisitos("¿Cuáles son los requisitos para el traspaso de un vehículo?")
        self.assertIsNotNone(respuesta)
        self.assertIn("Resolución 12379 de 2012, Artículo 12", respuesta[0])
        self.assertIn("SOAT", respuesta[0])
        self.assertIn("SIMIT", respuesta[0])
        self.assertIn("FUN", respuesta[0])

    def test_detecta_tramites_comunes(self):
        self.assertEqual(detectar_tramite("hacer un traspaso de vehículo"), "traspaso")
        self.assertEqual(detectar_tramite("renovar mi pase"), "licencia")
        self.assertEqual(detectar_tramite("sacar duplicado de la tarjeta de propiedad"), "duplicado")
        self.assertEqual(detectar_tramite("levantar la prenda"), "prenda")
        self.assertEqual(detectar_tramite("cancelar la matricula por chatarrizacion"), "cancelacion")

    def test_detecta_tipo_vehiculo(self):
        self.assertEqual(detectar_tipo_vehiculo("traspaso de mi moto pulsar"), "moto")
        self.assertEqual(detectar_tipo_vehiculo("tarifa para un taxi"), "publico")
        self.assertEqual(detectar_tipo_vehiculo("traspaso de automovil mazda"), "automovil")


if __name__ == "__main__":
    unittest.main()
