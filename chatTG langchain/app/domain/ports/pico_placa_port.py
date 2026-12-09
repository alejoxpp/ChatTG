"""Puerto de gestión de reglas de pico y placa."""

from typing import Any, Protocol

from app.domain.entities.pico_placa import PicoPlacaEntry, TipoVehiculoPico


class PicoPlacaPort(Protocol):
    """Contrato para gestión de reglas de pico y placa."""

    async def listar(
        self,
        fecha: str | None = None,
        tipo_vehiculo: TipoVehiculoPico | None = None,
        activo: bool | None = None,
    ) -> list[PicoPlacaEntry]:
        """Lista reglas con filtros opcionales por fecha, tipo y estado."""
        ...

    async def get_vigente(
        self, fecha: str, tipo_vehiculo: TipoVehiculoPico
    ) -> PicoPlacaEntry | None:
        """Retorna la regla vigente para una fecha y tipo de vehículo."""
        ...

    async def crear(self, entrada: PicoPlacaEntry, usuario_id: int) -> PicoPlacaEntry:
        """Crea una regla de pico y placa."""
        ...

    async def actualizar(
        self, regla_id: int, datos: dict[str, Any], usuario_id: int
    ) -> PicoPlacaEntry | None:
        """Actualiza una regla de pico y placa."""
        ...

    async def eliminar(
        self, regla_id: int, usuario_id: int, hard: bool = False
    ) -> bool:
        """Elimina una regla; desactiva por defecto o borra la fila si ``hard``."""
        ...
