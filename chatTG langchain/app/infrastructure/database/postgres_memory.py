"""Persistencia en PostgreSQL de la memoria híbrida de 3 capas.

Implementa el puerto ``SessionMemoryPort`` para manejar ventana deslizante de
mensajes, slots estructurados (JSONB) y resumen asíncrono, aplicando control
de TTL y aislamiento por ``tenant_id`` en todas las operaciones.
"""

import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Literal, cast

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.exceptions import DatabaseConnectionError, SessionNotFoundError
from app.domain.entities.chat import ChatTurn, SessionMemory

LOGGER = logging.getLogger(__name__)


class PostgresSessionMemory:
    """Adaptador de memoria conversacional persistente en PostgreSQL.

    Capa 1: últimos ``window_size`` mensajes sanitizados (4-6).
    Capa 2: ``extracted_slots`` en ``chat_sessions``.
    Capa 3: ``session_summary`` actualizado en segundo plano.

    Attributes:
        _engine (AsyncEngine): Motor asíncrono para ejecutar consultas SQL.
        _window_size (int): Tamaño de la ventana deslizante de mensajes.
        _ttl_days (int): Días de vigencia antes de expirar la sesión.
    """

    def __init__(self, engine: AsyncEngine, window_size: int, ttl_days: int) -> None:
        """Inicializa el adaptador con políticas de retención y ventana.

        Args:
            engine (AsyncEngine): Motor asíncrono de SQLAlchemy.
            window_size (int): Cantidad de mensajes recientes a recuperar (4-6).
            ttl_days (int): Tiempo de vida de la sesión en días.

        Returns:
            None: Construye la instancia del adaptador de memoria.

        Raises:
            ValueError: Si ``window_size`` o ``ttl_days`` están fuera de rango.

        Example:
            >>> PostgresSessionMemory(engine, window_size=6, ttl_days=30)
        """
        if not 4 <= window_size <= 6:
            raise ValueError("window_size debe estar entre 4 y 6.")
        if ttl_days < 1:
            raise ValueError("ttl_days debe ser mayor o igual a 1.")
        self._engine = engine
        self._window_size = window_size
        self._ttl_days = ttl_days

    async def load(self, session_id: str, tenant_id: str) -> SessionMemory:
        """Carga una sesión activa o la crea para el tenant solicitado.

        Garantiza aislamiento multi-tenant verificando propietario y TTL, y
        recupera las tres capas de memoria necesarias para la orquestación.

        Args:
            session_id (str): UUID textual enviado por el cliente.
            tenant_id (str): Organismo de tránsito propietario de la sesión.

        Returns:
            SessionMemory: Slots, resumen y ventana reciente de mensajes.

        Raises:
            SessionNotFoundError: Si la sesión pertenece a otro tenant o expiró.
            DatabaseConnectionError: Si PostgreSQL no permite cargar la memoria.

        Example:
            >>> await memory.load("uuid", "giron")
        """
        try:
            async with self._engine.begin() as connection:
                await connection.execute(
                    text(
                        """
                        INSERT INTO chat_sessions (session_id, tenant_id, expires_at)
                        VALUES (CAST(:session_id AS uuid), :tenant_id, :expires_at)
                        ON CONFLICT (session_id) DO UPDATE SET
                            tenant_id = EXCLUDED.tenant_id,
                            expires_at = EXCLUDED.expires_at,
                            updated_at = NOW()
                        """
                    ),
                    {
                        "session_id": session_id,
                        "tenant_id": tenant_id,
                        "expires_at": self._new_expiry(),
                    },
                )
                session_result = await connection.execute(
                    text(
                        """
                        SELECT extracted_slots, session_summary
                        FROM chat_sessions
                        WHERE session_id = CAST(:session_id AS uuid)
                          AND tenant_id = :tenant_id
                          AND expires_at > NOW()
                        """
                    ),
                    {"session_id": session_id, "tenant_id": tenant_id},
                )
                session = session_result.mappings().first()
                if session is None:
                    raise SessionNotFoundError(
                        "La sesión no existe, expiró o no pertenece al tenant."
                    )
                message_result = await connection.execute(
                    text(
                        """
                        SELECT role, content
                        FROM (
                            SELECT role, content, created_at
                            FROM chat_messages
                            WHERE session_id = CAST(:session_id AS uuid)
                              AND tenant_id = :tenant_id
                            ORDER BY created_at DESC
                            LIMIT :window_size
                        ) AS recent
                        ORDER BY created_at ASC
                        """
                    ),
                    {
                        "session_id": session_id,
                        "tenant_id": tenant_id,
                        "window_size": self._window_size,
                    },
                )
                turns = tuple(
                    ChatTurn(
                        role=cast(Literal["user", "assistant"], row["role"]),
                        content=str(row["content"]),
                    )
                    for row in message_result.mappings().all()
                )
            return SessionMemory(
                session_id=session_id,
                tenant_id=tenant_id,
                turns=turns,
                extracted_slots=dict(session["extracted_slots"] or {}),
                summary=str(session["session_summary"] or ""),
            )
        except SessionNotFoundError:
            raise
        except (SQLAlchemyError, Exception) as error:
            LOGGER.exception("Falló la carga de memoria para sesión=%s", session_id)
            raise DatabaseConnectionError("No fue posible cargar la memoria de sesión.") from error

    async def save_turns(
        self, session_id: str, tenant_id: str, user_text: str, assistant_text: str
    ) -> None:
        """Guarda el par de mensajes sanitizados y extiende el TTL.

        Args:
            session_id (str): UUID textual de la sesión.
            tenant_id (str): Tenant propietario de la sesión.
            user_text (str): Mensaje ciudadano ya anonimizado.
            assistant_text (str): Respuesta ya anonimizada.

        Returns:
            None: Confirma la persistencia del turno y la renovación de TTL.

        Raises:
            SessionNotFoundError: Si no hay sesión activa asociada al tenant.
            DatabaseConnectionError: Si falla la persistencia.

        Example:
            >>> await memory.save_turns("uuid", "giron", "msg", "resp")
        """
        await self._ensure_active(session_id, tenant_id)
        try:
            async with self._engine.begin() as connection:
                await connection.execute(
                    text(
                        """
                        INSERT INTO chat_messages (session_id, tenant_id, role, content)
                        VALUES
                            (CAST(:session_id AS uuid), :tenant_id, 'user', :user_text),
                            (CAST(:session_id AS uuid), :tenant_id, 'assistant', :assistant_text)
                        """
                    ),
                    {
                        "session_id": session_id,
                        "tenant_id": tenant_id,
                        "user_text": user_text,
                        "assistant_text": assistant_text,
                    },
                )
                await connection.execute(
                    text(
                        """
                        UPDATE chat_sessions
                        SET updated_at = NOW(), expires_at = :expires_at
                        WHERE session_id = CAST(:session_id AS uuid) AND tenant_id = :tenant_id
                        """
                    ),
                    {
                        "session_id": session_id,
                        "tenant_id": tenant_id,
                        "expires_at": self._new_expiry(),
                    },
                )
        except (SQLAlchemyError, Exception) as error:
            LOGGER.exception("Falló el guardado de mensajes para sesión=%s", session_id)
            raise DatabaseConnectionError("No fue posible persistir la conversación.") from error

    async def update_slots(
        self, session_id: str, tenant_id: str, slots: dict[str, str | None]
    ) -> None:
        """Fusiona slots informados con el estado estructurado existente.

        Args:
            session_id (str): UUID textual de la sesión.
            tenant_id (str): Tenant propietario de la sesión.
            slots (dict[str, str | None]): Slots a fusionar en JSONB.

        Returns:
            None: Confirma la actualización de la Capa 2 de memoria.

        Raises:
            SessionNotFoundError: Si la sesión no es válida o expiró.
            DatabaseConnectionError: Si falla la persistencia.

        Example:
            >>> await memory.update_slots("uuid", "giron", {"tramite": "traspaso"})
        """
        await self._ensure_active(session_id, tenant_id)
        try:
            async with self._engine.begin() as connection:
                await connection.execute(
                    text(
                        """
                        UPDATE chat_sessions
                        SET extracted_slots = extracted_slots || CAST(:slots AS jsonb),
                            updated_at = NOW()
                        WHERE session_id = CAST(:session_id AS uuid) AND tenant_id = :tenant_id
                        """
                    ),
                    {
                        "session_id": session_id,
                        "tenant_id": tenant_id,
                        "slots": self._json(slots),
                    },
                )
        except (SQLAlchemyError, Exception) as error:
            LOGGER.exception("Falló la actualización de slots para sesión=%s", session_id)
            raise DatabaseConnectionError(
                "No fue posible actualizar los datos de sesión."
            ) from error

    async def update_summary(self, session_id: str, tenant_id: str, summary: str) -> None:
        """Actualiza el resumen asíncrono solo si la sesión sigue activa.

        Args:
            session_id (str): UUID textual de la sesión.
            tenant_id (str): Tenant propietario de la sesión.
            summary (str): Resumen generado por FAST_MODEL.

        Returns:
            None: Confirma la actualización de la Capa 3 de memoria.

        Raises:
            SessionNotFoundError: Si la sesión expiró antes de actualizar.
            DatabaseConnectionError: Si falla la persistencia.

        Example:
            >>> await memory.update_summary("uuid", "giron", "Consulta de traspaso")
        """
        await self._ensure_active(session_id, tenant_id)
        try:
            async with self._engine.begin() as connection:
                result = await connection.execute(
                    text(
                        """
                        UPDATE chat_sessions
                        SET session_summary = :summary, updated_at = NOW()
                        WHERE session_id = CAST(:session_id AS uuid)
                          AND tenant_id = :tenant_id AND expires_at > NOW()
                        """
                    ),
                    {"session_id": session_id, "tenant_id": tenant_id, "summary": summary},
                )
                if result.rowcount != 1:
                    raise SessionNotFoundError(
                        "La sesión expiró antes de actualizar el resumen."
                    )
        except SessionNotFoundError:
            raise
        except (SQLAlchemyError, Exception) as error:
            LOGGER.exception("Falló la actualización de resumen para sesión=%s", session_id)
            raise DatabaseConnectionError("No fue posible actualizar el resumen.") from error

    async def _ensure_active(self, session_id: str, tenant_id: str) -> None:
        """Comprueba propietario y TTL antes de modificar el estado de sesión.

        Args:
            session_id (str): UUID textual de la sesión.
            tenant_id (str): Tenant propietario esperado.

        Returns:
            None: Finaliza si la sesión es válida y activa.

        Raises:
            SessionNotFoundError: Si la sesión no existe, expiró o no coincide.
            DatabaseConnectionError: Si falla la validación en base de datos.

        Example:
            >>> await self._ensure_active("uuid", "giron")
        """
        try:
            async with self._engine.connect() as connection:
                result = await connection.execute(
                    text(
                        """
                        SELECT 1 FROM chat_sessions
                        WHERE session_id = CAST(:session_id AS uuid)
                          AND tenant_id = :tenant_id AND expires_at > NOW()
                        """
                    ),
                    {"session_id": session_id, "tenant_id": tenant_id},
                )
                if result.first() is None:
                    raise SessionNotFoundError(
                        "La sesión no existe, expiró o no pertenece al tenant."
                    )
        except SessionNotFoundError:
            raise
        except (SQLAlchemyError, Exception) as error:
            LOGGER.exception("Falló la validación de sesión=%s", session_id)
            raise DatabaseConnectionError("No fue posible validar la sesión.") from error

    def _new_expiry(self) -> datetime:
        """Calcula el vencimiento de sesión a partir del TTL configurado.

        Returns:
            datetime: Marca temporal UTC de expiración.

        Example:
            >>> isinstance(self._new_expiry(), datetime)
            True
        """
        return datetime.now(UTC).replace(tzinfo=None) + timedelta(days=self._ttl_days)

    @staticmethod
    def _json(value: dict[str, str | None]) -> str:
        """Serializa slots a JSON para almacenamiento en columna JSONB.

        Args:
            value (dict[str, str | None]): Slots estructurados a persistir.

        Returns:
            str: Representación JSON en texto.

        Example:
            >>> PostgresSessionMemory._json({"tramite": "traspaso"})
            '{"tramite": "traspaso"}'
        """
        return json.dumps(value, ensure_ascii=False)