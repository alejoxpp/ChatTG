"""Autenticación del panel admin mediante API key simple.

Implementa AuthPort validando la clave enviada en el header X-Admin-Key
contra la tabla admin_users de PostgreSQL usando acceso asíncrono.
"""

import asyncio
import logging
from datetime import datetime, timezone

from app.core.config import get_settings
from app.domain.entities.admin import AdminSession, AdminUser
from app.domain.ports.auth_port import AuthPort
from app.infrastructure.database.connection import create_database_engine
from sqlalchemy import text

LOGGER = logging.getLogger(__name__)


class ApiKeyAuthAdapter(AuthPort):
    """Autenticación basada en API key almacenada en base de datos."""

    def __init__(self) -> None:
        self._settings = get_settings()
        self._engine = create_database_engine(self._settings)

    def authenticate(self, api_key: str) -> AdminSession | None:
        """Autentica un usuario mediante su API key."""
        expected_key = self._settings.admin_api_key.get_secret_value()
        if api_key != expected_key:
            LOGGER.warning("Intento de autenticación con API key inválida")
            return None
        return asyncio.run(self._authenticate_async(api_key))

    async def _authenticate_async(self, api_key: str) -> AdminSession | None:
        async with self._engine.connect() as conn:
            result = await conn.execute(
                text(
                    "SELECT id, email, rol, activo, creado_en "
                    "FROM admin_users WHERE email = 'admin@chattg.local'"
                )
            )
            row = result.fetchone()

        if not row:
            return await self._bootstrap_admin_user_async(api_key)

        user_id, email, rol, activo, creado_en = row
        if not activo:
            LOGGER.warning("Usuario inactivo intentó autenticarse: %s", email)
            return None

        return AdminSession(
            user=AdminUser(
                id=user_id,
                email=email,
                rol=rol,  # type: ignore[arg-type]
                activo=activo,
                creado_en=creado_en,
            ),
            api_key=api_key,
            autenticado_en=datetime.now(timezone.utc),
        )

    def get_user_by_email(self, email: str) -> AdminUser | None:
        """Recupera un usuario admin por su correo electrónico."""
        return asyncio.run(self._get_user_by_email_async(email))

    async def _get_user_by_email_async(self, email: str) -> AdminUser | None:
        async with self._engine.connect() as conn:
            result = await conn.execute(
                text(
                    "SELECT id, email, rol, activo, creado_en "
                    "FROM admin_users WHERE email = :email"
                ),
                {"email": email},
            )
            row = result.fetchone()

        if not row:
            return None

        user_id, email_val, rol, activo, creado_en = row
        return AdminUser(
            id=user_id,
            email=email_val,
            rol=rol,  # type: ignore[arg-type]
            activo=activo,
            creado_en=creado_en,
        )

    def has_permission(self, user: AdminUser, action: str) -> bool:
        """Valida si un usuario tiene permiso para ejecutar una acción."""
        if not user.activo:
            return False
        rol_permisos: dict[str, set[str]] = {
            "admin": {"crear", "editar", "publicar", "archivar", "restaurar", "leer", "eliminar", "importar"},
            "editor": {"crear", "editar", "publicar", "archivar", "restaurar", "leer"},
            "solo_lectura": {"leer"},
        }
        return action in rol_permisos.get(user.rol, set())

    def is_active(self, user: AdminUser) -> bool:
        """Indica si el usuario está activo y puede acceder al panel."""
        return user.activo

    async def _bootstrap_admin_user_async(
        self, api_key: str
    ) -> AdminSession | None:
        """Crea un usuario administrador inicial si no existe ninguno."""
        from passlib.context import CryptContext

        pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
        async with self._engine.begin() as conn:
            existente = await conn.execute(
                text("SELECT id FROM admin_users LIMIT 1")
            )
            if existente.fetchone():
                return None

            password_hash = pwd_context.hash("admin123")
            result = await conn.execute(
                text(
                    "INSERT INTO admin_users (email, password_hash, rol, activo) "
                    "VALUES ('admin@chattg.local', :hash, 'admin', true) "
                    "RETURNING id, email, rol, activo, creado_en"
                ),
                {"hash": password_hash},
            )
            row = result.fetchone()

        if not row:
            return None

        user_id, email, rol, activo, creado_en = row
        LOGGER.info(
            "Usuario administrador inicial creado: %s (rol=%s)", email, rol
        )

        return AdminSession(
            user=AdminUser(
                id=user_id,
                email=email,
                rol=rol,  # type: ignore[arg-type]
                activo=activo,
                creado_en=creado_en,
            ),
            api_key=api_key,
            autenticado_en=datetime.now(timezone.utc),
        )
