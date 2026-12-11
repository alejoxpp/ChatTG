"""Puerto de repositorio de contenido editable para el panel de administración.

Define la interfaz para el ciclo de vida borrador > publicado > archivado de
contenido gestionado desde el panel, con versiones y metadatos de editor.
"""

import builtins
from typing import Any, Protocol


class ContentRepositoryPort(Protocol):
    """Contrato para gestión de contenido editable del panel.

    Cada tipo de dato (calendario, tarifas, sede, canales, avisos, chunks)
    tiene su propio repositorio que implementa este puerto con las reglas de
    negocio específicas de cada entidad.
    """

    def get(self, entidad: str, entidad_id: str) -> dict[str, Any] | None:
        """Recupera una entidad por su identificador.

        Args:
            entidad (str): Tipo de entidad (calendar, tariff, sede, etc.).
            entidad_id (str): Identificador único de la entidad.

        Returns:
            dict | None: Datos de la entidad o None si no existe.
        """
        ...

    def list(
        self,
        entidad: str,
        filtros: dict[str, Any] | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> builtins.list[dict[str, Any]]:
        """Lista entidades de un tipo con filtros opcionales.

        Args:
            entidad (str): Tipo de entidad.
            filtros (dict | None): Criterios de filtro (vigencia, activo, etc.).
            limit (int): Máximo de resultados.
            offset (int): Desplazamiento para paginación.

        Returns:
            list[dict]: Lista de entidades.
        """
        ...

    def create(self, entidad: str, datos: dict[str, Any], usuario_id: int) -> dict[str, Any]:
        """Crea una nueva entidad en estado borrador.

        Args:
            entidad (str): Tipo de entidad.
            datos (dict): Datos iniciales de la entidad.
            usuario_id (int): Usuario que crea el borrador.

        Returns:
            dict: Entidad creada con estado 'borrador'.
        """
        ...

    def update(
        self,
        entidad: str,
        entidad_id: str,
        datos: dict[str, Any],
        usuario_id: int,
        version: int | None = None,
    ) -> dict[str, Any]:
        """Actualiza una entidad creando una nueva versión borrador.

        Args:
            entidad (str): Tipo de entidad.
            entidad_id (str): Identificador de la entidad.
            datos (dict): Datos actualizados.
            usuario_id (int): Usuario que realiza la actualización.
            version (int | None): Versión base para la actualización.

        Returns:
            dict: Nueva versión borrador de la entidad.
        """
        ...

    def publish(
        self,
        entidad: str,
        entidad_id: str,
        usuario_id: int,
        recalcular_embedding: bool = False,
    ) -> dict[str, Any]:
        """Publica una entidad (borrador > publicado).

        Para contenido basado en texto (chunks), recalcula embeddings de
        forma transaccional; si falla, se mantiene la versión anterior.

        Args:
            entidad (str): Tipo de entidad.
            entidad_id (str): Identificador de la entidad.
            usuario_id (int): Usuario que publica.
            recalcular_embedding (bool): Si recalcular embedding del chunk.

        Returns:
            dict: Entidad publicada.

        Raises:
            ValueError: Si la entidad no está en estado borrador.
            RuntimeError: Si falla el recálculo transaccional.
        """
        ...

    def archive(self, entidad: str, entidad_id: str, usuario_id: int) -> dict[str, Any]:
        """Archiva una entidad (publicado > archivado).

        Args:
            entidad (str): Tipo de entidad.
            entidad_id (str): Identificador de la entidad.
            usuario_id (int): Usuario que archiva.

        Returns:
            dict: Entidad archivada.
        """
        ...

    def restore(self, entidad: str, entidad_id: str, usuario_id: int) -> dict[str, Any]:
        """Restaura una entidad archivada a estado borrador.

        Args:
            entidad (str): Tipo de entidad.
            entidad_id (str): Identificador de la entidad.
            usuario_id (int): Usuario que restaura.

        Returns:
            dict: Entidad restaurada.
        """
        ...

    def diff(
        self,
        entidad: str,
        entidad_id: str,
        version_origen: int,
        version_destino: int,
    ) -> dict[str, Any]:
        """Calcula diferencias entre dos versiones de una entidad.

        Args:
            entidad (str): Tipo de entidad.
            entidad_id (str): Identificador de la entidad.
            version_origen (int): Versión de origen.
            version_destino (int): Versión de destino.

        Returns:
            dict: Diferencias entre versiones (campos añadidos, modificados,
                eliminados).
        """
        ...

    def versions(self, entidad: str, entidad_id: str) -> builtins.list[dict[str, Any]]:
        """Lista todas las versiones de una entidad.

        Args:
            entidad (str): Tipo de entidad.
            entidad_id (str): Identificador de la entidad.

        Returns:
            list[dict]: Lista de versiones con metadatos.
        """
        ...
