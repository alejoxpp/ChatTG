"""Entidades de dominio para el calendario de atención.

Estructuras puras, independientes de frameworks, usadas por la capa de aplicación
para gestionar horarios regulares, festivos, cierres parciales/totales,
horarios especiales, jornadas extraordinarias y fallas temporales.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal


TipoCalendario = Literal[
    "regular",
    "festivo",
    "cierre_parcial",
    "cierre_total",
    "horario_especial",
    "jornada_extraordinaria",
    "falla_temporal",
]


@dataclass(frozen=True, slots=True)
class CalendarEntry:
    """Entrada del calendario de atención con vigencia y prioridad.

    Representa un rango de fechas con un tipo de atención (regular, festivo,
    cierre, etc.) y los servicios afectados. La prioridad determina qué
    entrada prevalece cuando se solapan rangos.

    Attributes:
        id (int | None): Identificador único en base de datos (None al crear).
        tipo (TipoCalendario): Tipo de atención del rango de fechas.
        fecha_inicio (datetime): Fecha y hora de inicio del rango (Bogotá).
        fecha_fin (datetime): Fecha y hora de fin del rango (Bogotá).
        hora_inicio (str | None): Hora de inicio en formato HH:MM (opcional).
        hora_fin (str | None): Hora de fin en formato HH:MM (opcional).
        servicios_afectados (list[str]): Lista de servicios afectados (ej.
            ["traspaso", "matricula"]). Vacío = todos los servicios.
        mensaje_publico (str | None): Mensaje para el ciudadano en cierres.
        nota_interna (str | None): Nota interna para el equipo técnico.
        acto_soporte (str | None): Acto de soporte asociado al cierre.
        prioridad (int): Prioridad de resolución (1=máxima, mayor número=menor
            prioridad). Cierre o falla urgente > excepción > festivo > regular.
        vigente_desde (datetime): Fecha desde la cual la entrada está vigente.
        vigente_hasta (datetime | None): Fecha hasta la cual está vigente.
        creado_en (datetime | None): Fecha de creación.
        actualizado_en (datetime | None): Fecha de última actualización.
    """

    fecha_inicio: datetime
    fecha_fin: datetime
    tipo: TipoCalendario = "regular"
    hora_inicio: str | None = None
    hora_fin: str | None = None
    servicios_afectados: list[str] = field(default_factory=list)
    mensaje_publico: str | None = None
    nota_interna: str | None = None
    acto_soporte: str | None = None
    prioridad: int = 1
    vigente_desde: datetime | None = None
    vigente_hasta: datetime | None = None
    creado_en: datetime | None = None
    actualizado_en: datetime | None = None
    id: int | None = None
