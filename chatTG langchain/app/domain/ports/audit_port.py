"""Puerto de auditoría para el panel de administración.

Define la interfaz para registrar acciones ejecutadas por usuarios del panel
admin, con trazabilidad de quién, qué, cuándo y cómo cambió cada entidad.
"""

from typing import Any, Protocol

from app.domain.entities.admin import AuditEntry


class AuditPort(Protocol):
    """Contrato para el registro de auditoría del panel de edición.

    Implementaciones concretas persisten entradas de auditoría en la base de
    datos, permitiendo trazabilidad completa de cambios de contenido.
    """

    async def register(
        self,
        accion: str,
        entidad: str,
        entidad_id: str,
        usuario_id: int | None = None,
        datos_antes: dict[str, Any] | None = None,
        datos_despues: dict[str, Any] | None = None,
        ip: str | None = None,
    ) -> AuditEntry:
        """Registra una acción de auditoría.

        Args:
            accion (str): Tipo de acción (crear, editar, publicar, archivar,
                restaurar, eliminar, importar).
            entidad (str): Nombre de la entidad afectada.
            entidad_id (str): Identificador de la entidad afectada.
            usuario_id (int | None): Usuario que ejecutó la acción.
            datos_antes (dict | None): Estado anterior de la entidad.
            datos_despues (dict | None): Estado después de la acción.
            ip (str | None): Dirección IP del solicitante.

        Returns:
            AuditEntry: Entrada de auditoría creada.
        """
        ...

    async def list(
        self,
        entidad: str | None = None,
        accion: str | None = None,
        usuario_id: int | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[AuditEntry]:
        """Lista entradas de auditoría con filtros opcionales.

        Args:
            entidad (str | None): Filtrar por nombre de entidad.
            accion (str | None): Filtrar por tipo de acción.
            usuario_id (int | None): Filtrar por usuario.
            limit (int): Máximo de resultados a retornar.
            offset (int): Desplazamiento para paginación.

        Returns:
            list[AuditEntry]: Entradas de auditoría filtradas.
        """
        ...
