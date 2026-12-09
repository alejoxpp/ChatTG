"""Entidades de dominio para tarifas versionadas.

Estructuras puras, independientes de frameworks, usadas por la capa de aplicación
para gestionar la tabla versionada de tarifas de tránsito.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal


TipoVehiculo = Literal["AUTO", "MOTO", "MAQ", "SEMI"]


@dataclass(frozen=True, slots=True)
class TarifaEntry:
    """Entrada de tarifa versiónada.

    Representa una tarifa oficial para un trámite, tipo de vehículo y vigencia
    dada. Las tarifas son inmutables una vez publicadas; los cambios se
    modelan como nuevas versiones.

    Attributes:
        id (int | None): Identificador único en base de datos (None al crear).
        vigencia (int): Año de vigencia de la tarifa (ej. 2027).
        tipo_vehiculo (TipoVehiculo): Clase vehicular (AUTO, MOTO, MAQ, SEMI).
        tramite (str): Llave de taxonomía del trámite (ej. "traspaso").
        concepto (str): Nombre del concepto de la tarifa.
        valor (int): Valor en moneda local (centavos o unidades enteras).
        moneda (str): Código de moneda (ej. "COP").
        fuente (str | None): Fuente de la tarifa (PDF, resolución, etc.).
        fecha_publicacion (datetime): Fecha de publicación oficial.
        vigente_desde (datetime): Fecha desde la cual la tarifa está vigente.
        vigente_hasta (datetime | None): Fecha hasta la cual está vigente.
        version (int): Número de versión de la tarifa.
        es_borrado (bool): Indica si la tarifa está marcada como borrada.
        creado_en (datetime | None): Fecha de creación.
        actualizado_en (datetime | None): Fecha de última actualización.
    """

    vigencia: int
    tipo_vehiculo: TipoVehiculo
    tramite: str
    concepto: str
    valor: int
    moneda: str = "COP"
    fuente: str | None = None
    fecha_publicacion: datetime | None = None
    vigente_desde: datetime | None = None
    vigente_hasta: datetime | None = None
    version: int = 1
    es_borrado: bool = False
    creado_en: datetime | None = None
    actualizado_en: datetime | None = None
    id: int | None = None
