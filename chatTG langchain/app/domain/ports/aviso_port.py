"""Puerto de gestión de avisos con vigencia."""

from typing import Any, Protocol

from app.domain.entities.sede_canal_aviso import AvisoEntry


class AvisoPort(Protocol):
    """Contrato para gestión de avisos."""

    async def listar(
        self,
        tenant_id: str,
        activo: bool | None = None,
        fecha: str | None = None,
    ) -> list[AvisoEntry]:
        """Lista avisos con filtros opcionales por activo y fecha de vigencia."""
        ...

    async def crear(self, entrada: AvisoEntry, usuario_id: int) -> AvisoEntry:
        """Crea un aviso."""
        ...

    async def actualizar(
        self, aviso_id: int, datos: dict[str, Any], usuario_id: int
    ) -> AvisoEntry | None:
        """Actualiza un aviso."""
        ...

    async def eliminar(
        self, aviso_id: int, usuario_id: int, hard: bool = False
    ) -> bool:
        """Elimina un aviso; desactiva por defecto o borra la fila si ``hard``."""
        ...
