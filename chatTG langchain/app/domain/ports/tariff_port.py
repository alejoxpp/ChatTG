"""Puerto de tarifas versionadas.

Define la interfaz para consultar, importar y comparar tarifas de tránsito.
"""

from typing import Protocol

from app.domain.entities.tariff import TarifaEntry, TipoVehiculo


class TariffPort(Protocol):
    """Contrato para la gestión de tarifas versionadas.

    Implementaciones concretas permiten consultar la tarifa vigente para un
    trámite y tipo de vehículo dado, importar tarifas desde CSV y comparar
    versiones entre vigencias.
    """

    async def get_tarifa_vigente(
        self,
        tenant_id: str,
        tramite: str,
        tipo_vehiculo: TipoVehiculo,
        vigencia: int | None = None,
        fecha: str | None = None,
    ) -> TarifaEntry | None:
        """Retorna la tarifa vigente para un trámite y tipo de vehículo.

        Si no se indica vigencia, se usa la más reciente disponible.
        Si se indica fecha, se filtra por vigencia_desde/vigente_hasta.

        Args:
            tenant_id (str): Identificador del organismo.
            tramite (str): Llave de taxonomía del trámite.
            tipo_vehiculo (TipoVehiculo): Clase vehicular.
            vigencia (int | None): Año de vigencia (ej. 2027).
            fecha (str | None): Fecha en formato YYYY-MM-DD para filtrar por
                vigencia.

        Returns:
            TarifaEntry | None: Tarifa vigente o None si no existe.
        """
        ...

    async def listar(
        self,
        tenant_id: str,
        vigencia: int | None = None,
        tipo_vehiculo: TipoVehiculo | None = None,
        tramite: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[TarifaEntry]:
        """Lista tarifas con filtros opcionales."""
        ...

    async def crear(self, entrada: TarifaEntry, usuario_id: int) -> TarifaEntry:
        """Crea una nueva entrada de tarifa."""
        ...

    async def eliminar(
        self, tarifa_id: int, usuario_id: int, hard: bool = False
    ) -> bool:
        """Marca una tarifa como borrada o la borra de la BD si ``hard``."""
        ...
