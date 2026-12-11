"""Entidades de dominio para autenticación, autorización y auditoría del panel admin.

Estructuras puras, independientes de frameworks, usadas por la capa de aplicación
para gestionar acceso al panel de edición con roles y trazabilidad de acciones.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal


@dataclass(frozen=True, slots=True)
class AdminUser:
    """Usuario del panel de edición con rol de autorización.

    Attributes:
        id (int): Identificador único del usuario.
        email (str): Correo electrónico único para acceso.
        rol (Literal["admin", "editor", "solo_lectura"]): Rol que determina los
            permisos sobre el panel de edición.
        activo (bool): Indica si el usuario puede acceder al panel.
        creado_en (datetime): Fecha de creación del usuario.
    """

    id: int
    email: str
    rol: Literal["admin", "editor", "solo_lectura"]
    activo: bool = True
    creado_en: datetime | None = None


@dataclass(frozen=True, slots=True)
class AuditEntry:
    """Registro de auditoría de una acción en el panel de edición.

    Attributes:
        id (int): Identificador único del registro.
        usuario_id (int | None): Usuario que ejecutó la acción (nullable para
            acciones del sistema).
        accion (str): Tipo de acción (crear, editar, publicar, archivar, etc.).
        entidad (str): Nombre de la entidad afectada (ej. "calendar", "tariff").
        entidad_id (str): Identificador de la entidad afectada.
        datos_antes (dict | None): Estado anterior de la entidad.
        datos_despues (dict | None): Estado después de la acción.
        ip (str | None): Dirección IP del solicitante.
        fecha (datetime): Fecha y hora de la acción.
    """

    id: int
    accion: str
    entidad: str
    entidad_id: str
    usuario_id: int | None = None
    datos_antes: dict[str, Any] | None = None
    datos_despues: dict[str, Any] | None = None
    ip: str | None = None
    fecha: datetime | None = None


@dataclass(frozen=True, slots=True)
class AdminSession:
    """Sesión autenticada de un usuario admin en el panel.

    Attributes:
        user (AdminUser): Usuario autenticado.
        api_key (str): Clave de API usada para la autenticación.
        autenticado_en (datetime): Momento de la autenticación.
    """

    user: AdminUser
    api_key: str
    autenticado_en: datetime
