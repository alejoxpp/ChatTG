"""Puerto de gestión de canales de atención."""

from typing import Any, Protocol

from app.domain.entities.sede_canal_aviso import CanalEntry, TipoCanal


class CanalPort(Protocol):
    """Contrato para gestión de canales de atención."""

    async def listar(
        self, tenant_id: str, activo: bool | None = None, tipo: TipoCanal | None = None
    ) -> list[CanalEntry]:
        """Lista canales con filtros opcionales."""
        ...

    async def crear(self, entrada: CanalEntry, usuario_id: int) -> CanalEntry:
        """Crea un canal."""
        ...

    async def actualizar(
        self, canal_id: int, datos: dict[str, Any], usuario_id: int
    ) -> CanalEntry | None:
        """Actualiza un canal."""
        ...

    async def eliminar(
        self, canal_id: int, usuario_id: int, hard: bool = False
    ) -> bool:
        """Elimina un canal; desactiva por defecto o borra la fila si ``hard``."""
        ...
