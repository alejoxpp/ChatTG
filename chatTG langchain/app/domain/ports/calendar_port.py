"""Puerto del calendario de atención.

Define la interfaz para consultar y gestionar el calendario de atención de
tránsito, con resolución de horarios vigentes por fecha y prioridad.
"""

from typing import Any, Protocol

from app.domain.entities.calendar import CalendarEntry, TipoCalendario


class CalendarPort(Protocol):
    """Contrato para el calendario de atención del panel de edición.

    Implementaciones concretas permiten consultar qué horario aplica en una
    fecha dada, crear/editar entradas de calendario y listarlas.
    """

    async def get_horario_vigente(
        self, tenant_id: str, fecha: str
    ) -> CalendarEntry | None:
        """Retorna la entrada de calendario vigente para una fecha dada.

        La resolución considera prioridad: cierre o falla urgente > excepción
        > festivo > regular. Si hay varias entradas con la misma prioridad,
        se selecciona la más específica (menor rango de fechas).

        Args:
            tenant_id (str): Identificador del organismo (ej. "giron").
            fecha (str): Fecha en formato YYYY-MM-DD (zona horaria Bogotá).

        Returns:
            CalendarEntry | None: Entrada vigente o None si no hay calendario.
        """
        ...

    async def list(
        self,
        tenant_id: str,
        tipo: TipoCalendario | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[CalendarEntry]:
        """Lista entradas de calendario con filtros opcionales.

        Args:
            tenant_id (str): Identificador del organismo.
            tipo (TipoCalendario | None): Filtrar por tipo de entrada.
            limit (int): Máximo de resultados.
            offset (int): Desplazamiento para paginación.

        Returns:
            list[CalendarEntry]: Entradas de calendario filtradas.
        """
        ...

    async def create(self, entry: CalendarEntry, usuario_id: int) -> CalendarEntry:
        """Crea una nueva entrada de calendario.

        Args:
            entry (CalendarEntry): Datos de la entrada a crear.
            usuario_id (int): Usuario que crea la entrada.

        Returns:
            CalendarEntry: Entrada creada con identificador asignado.
        """
        ...

    async def update(
        self,
        entry_id: int,
        datos: dict[str, Any],
        usuario_id: int,
    ) -> CalendarEntry | None:
        """Actualiza una entrada de calendario existente.

        Args:
            entry_id (int): Identificador de la entrada.
            datos (dict): Campos a actualizar.
            usuario_id (int): Usuario que realiza la actualización.

        Returns:
            CalendarEntry | None: Entrada actualizada o None si no existe.
        """
        ...

    async def delete(self, entry_id: int, usuario_id: int) -> bool:
        """Elimina (desactiva) una entrada de calendario.

        Args:
            entry_id (int): Identificador de la entrada.
            usuario_id (int): Usuario que realiza la eliminación.

        Returns:
            bool: True si se eliminó, False si no existía.
        """
        ...
