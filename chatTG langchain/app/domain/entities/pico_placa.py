"""Entidad de dominio para reglas de pico y placa.

Representa la restricción vehicular de un día concreto: dígitos de placa
afectados, tipo de vehículo, horario y regla oficial con vigencia.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

TipoVehiculoPico = Literal["todos", "AUTO", "MOTO", "MAQ", "SEMI"]


@dataclass(frozen=True, slots=True)
class PicoPlacaEntry:
    """Entrada de pico y placa con vigencia.

    Attributes:
        fecha (datetime): Fecha a la que aplica la restricción.
        id (int | None): Identificador único en base de datos (None al crear).
        digitos (str | None): Dígitos de placa restringidos (ej. "1,2").
        tipo_vehiculo (TipoVehiculoPico): Tipo de vehículo ("todos" por defecto).
        horario_inicio (str | None): Hora de inicio en formato HH:MM.
        horario_fin (str | None): Hora de fin en formato HH:MM.
        activo (bool): Indica si la regla está activa.
        regla_oficial (str | None): Texto de la regla oficial publicada.
        vigencia_desde (datetime | None): Fecha desde la cual está vigente.
        creado_en (datetime | None): Fecha de creación.
        actualizado_en (datetime | None): Fecha de última actualización.
    """

    fecha: datetime
    id: int | None = None
    digitos: str | None = None
    tipo_vehiculo: TipoVehiculoPico = "todos"
    horario_inicio: str | None = None
    horario_fin: str | None = None
    activo: bool = True
    regla_oficial: str | None = None
    vigencia_desde: datetime | None = None
    creado_en: datetime | None = None
    actualizado_en: datetime | None = None
