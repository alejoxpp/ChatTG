"""Entidades de dominio para sedes, canales y avisos.

Estructuras puras para gestionar información de sede con vigencia,
canales de atención oficiales y avisos con rango de fechas.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal


@dataclass(frozen=True, slots=True)
class SedeEntry:
    """Entrada de sede con vigencia.

    Attributes:
        nombre (str): Nombre de la sede.
        id (int | None): Identificador único.
        direccion (str | None): Dirección física.
        telefonos (list[str]): Teléfonos de contacto.
        correos (list[str]): Correos electrónicos.
        portal_web (str | None): URL del portal web.
        activo (bool): Indica si la sede está activa.
        vigencia_desde (datetime): Fecha desde la cual está vigente.
        vigencia_hasta (datetime | None): Fecha hasta la cual está vigente.
    """

    nombre: str
    id: int | None = None
    direccion: str | None = None
    telefonos: list[str] = field(default_factory=list)
    correos: list[str] = field(default_factory=list)
    portal_web: str | None = None
    activo: bool = True
    vigencia_desde: datetime | None = None
    vigencia_hasta: datetime | None = None


TipoCanal = Literal["web", "whatsapp", "telefono", "email", "presencial"]


@dataclass(frozen=True, slots=True)
class CanalEntry:
    """Entrada de canal de atención oficial.

    Attributes:
        tipo (TipoCanal): Tipo de canal (web, whatsapp, telefono, email, presencial).
        valor (str): Valor del canal (URL, número, correo, etc.).
        id (int | None): Identificador único.
        activo (bool): Indica si el canal está activo.
        vigencia_desde (datetime): Fecha desde la cual está vigente.
        vigencia_hasta (datetime | None): Fecha hasta la cual está vigente.
    """

    tipo: TipoCanal
    valor: str
    id: int | None = None
    activo: bool = True
    vigencia_desde: datetime | None = None
    vigencia_hasta: datetime | None = None


@dataclass(frozen=True, slots=True)
class AvisoEntry:
    """Entrada de aviso con vigencia y canales asociados.

    Attributes:
        titulo (str): Título del aviso.
        contenido (str): Contenido del aviso.
        id (int | None): Identificador único.
        tipo (str): Tipo de aviso (general, urgente, informativo).
        fecha_inicio (datetime): Fecha de inicio de vigencia.
        fecha_fin (datetime): Fecha de fin de vigencia.
        canales (list[str]): Canales donde se publica el aviso.
        activo (bool): Indica si el aviso está activo.
    """

    titulo: str
    contenido: str
    id: int | None = None
    tipo: str = "general"
    fecha_inicio: datetime | None = None
    fecha_fin: datetime | None = None
    canales: list[str] = field(default_factory=list)
    activo: bool = True
