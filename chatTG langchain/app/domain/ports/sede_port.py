"""Puerto de gestión de sedes con vigencia."""

from typing import Any, Protocol

from app.domain.entities.sede_canal_aviso import SedeEntry


class SedePort(Protocol):
    """Contrato para gestión de sedes."""

    async def get_vigente(self, tenant_id: str) -> SedeEntry | None:
        """Retorna la sede vigente para el tenant."""
        ...

    async def listar(self, tenant_id: str, activo: bool | None = None) -> list[SedeEntry]:
        """Lista sedes con filtro opcional por activo."""
        ...

    async def crear(self, entrada: SedeEntry, usuario_id: int) -> SedeEntry:
        """Crea una sede."""
        ...

    async def actualizar(
        self, sede_id: int, datos: dict[str, Any], usuario_id: int
    ) -> SedeEntry | None:
        """Actualiza una sede."""
        ...

    async def eliminar(
        self, sede_id: int, usuario_id: int, hard: bool = False
    ) -> bool:
        """Elimina una sede; desactiva por defecto o borra la fila si ``hard``."""
        ...
