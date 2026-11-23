"""Contrato para la memoria híbrida de 3 capas en PostgreSQL.

Define las operaciones necesarias para gestionar ventana deslizante, slots
estructurados y resumen asíncrono de sesión con control de TTL.
"""

from typing import Protocol

from app.domain.entities.chat import SessionMemory


class SessionMemoryPort(Protocol):
    """Contrato de persistencia para la memoria conversacional por sesión.

    Responsabilidad única (SRP): encapsular acceso y actualización de las tres
    capas de memoria sin exponer detalles de almacenamiento.

    Attributes:
        None: La interfaz no impone estado interno.
    """

    async def load(self, session_id: str, tenant_id: str) -> SessionMemory:
        """Carga o inicializa la memoria activa de una sesión.

        Args:
            session_id (str): Identificador único de la sesión.
            tenant_id (str): Identificador del organismo de tránsito.

        Returns:
            SessionMemory: Estado consolidado con ventana, slots y resumen.

        Raises:
            LookupError: Si la sesión no existe, expiró o no pertenece al tenant.
            RuntimeError: Si falla la persistencia subyacente.

        Example:
            >>> await memory.load("uuid", "giron")
        """
        ...

    async def save_turns(
        self, session_id: str, tenant_id: str, user_text: str, assistant_text: str
    ) -> None:
        """Persiste un turno de conversación ya sanitizado.

        Args:
            session_id (str): Identificador único de la sesión.
            tenant_id (str): Identificador del organismo de tránsito.
            user_text (str): Mensaje del ciudadano sanitizado.
            assistant_text (str): Respuesta del asistente sanitizada.

        Returns:
            None: La operación confirma la persistencia del turno.

        Raises:
            LookupError: Si la sesión no es válida o no pertenece al tenant.
            RuntimeError: Si falla la persistencia subyacente.

        Example:
            >>> await memory.save_turns("uuid", "giron", "hola", "respuesta")
        """
        ...

    async def update_slots(
        self, session_id: str, tenant_id: str, slots: dict[str, str | None]
    ) -> None:
        """Actualiza los slots estructurados (Capa 2) de la sesión.

        Args:
            session_id (str): Identificador único de la sesión.
            tenant_id (str): Identificador del organismo de tránsito.
            slots (dict[str, str | None]): Campos extraídos o actualizados.

        Returns:
            None: La operación confirma la actualización de slots.

        Raises:
            LookupError: Si la sesión no es válida o no pertenece al tenant.
            RuntimeError: Si falla la persistencia subyacente.

        Example:
            >>> await memory.update_slots("uuid", "giron", {"tramite": "traspaso"})
        """
        ...

    async def update_summary(self, session_id: str, tenant_id: str, summary: str) -> None:
        """Actualiza el resumen asíncrono (Capa 3) de la sesión.

        Args:
            session_id (str): Identificador único de la sesión.
            tenant_id (str): Identificador del organismo de tránsito.
            summary (str): Resumen compacto generado en segundo plano.

        Returns:
            None: La operación confirma la actualización del resumen.

        Raises:
            LookupError: Si la sesión expiró o no pertenece al tenant.
            RuntimeError: Si falla la persistencia subyacente.

        Example:
            >>> await memory.update_summary("uuid", "giron", "Usuario consulta traspaso")
        """
        ...