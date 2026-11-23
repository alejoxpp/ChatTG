"""Contrato de sanitización de datos personales (PII).

Define la interfaz para enmascarar información sensible antes de persistirla
o enviarla a proveedores de modelos de lenguaje, en cumplimiento de la Ley
1581 de 2012 (Habeas Data Colombia).
"""

from typing import Protocol, runtime_checkable


@runtime_checkable
class PIISanitizerPort(Protocol):
    """Contrato para anonimizar datos personales en textos ciudadanos.

    Responsabilidad única (SRP): centralizar la sanitización de PII para que
    ninguna otra capa decida cómo se enmascaran cédulas, placas o teléfonos.

    Attributes:
        None: La interfaz no impone estado; las implementaciones pueden
            mantener patrones o configuración interna.
    """

    def sanitize(self, text: str) -> str:
        """Enmascara identificadores personales detectados en un texto.

        Args:
            text (str): Texto original proveniente del ciudadano o de un modelo.

        Returns:
            str: Texto con identificadores sensibles reemplazados por marcadores
            seguros.

        Raises:
            ValueError: Si el texto de entrada es inválido para la
                implementación concreta.

        Example:
            >>> sanitizer.sanitize("Traspaso placa ABC123, cédula 12345678")
            'Traspaso placa [PLACA], cédula [CEDULA]'
        """
        ...