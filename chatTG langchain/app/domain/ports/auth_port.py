"""Puerto de autenticación y autorización para el panel de administración.

Define la interfaz para verificar credenciales de acceso al panel admin
mediante API key simple y validar roles sobre acciones permitidas.
"""

from typing import Protocol

from app.domain.entities.admin import AdminSession, AdminUser


class AuthPort(Protocol):
    """Contrato para autenticación y autorización de usuarios admin.

    Implementaciones concretas resuelven la verificación de API keys,
    recuperación de usuarios y validación de permisos por rol.
    """

    def authenticate(self, api_key: str) -> AdminSession | None:
        """Autentica un usuario mediante su API key.

        Args:
            api_key (str): Clave de API enviada en el header X-Admin-Key.

        Returns:
            AdminSession | None: Sesión válida si la key es correcta y el
                usuario está activo; None en caso contrario.
        """
        ...

    def get_user_by_email(self, email: str) -> AdminUser | None:
        """Recupera un usuario admin por su correo electrónico.

        Args:
            email (str): Correo electrónico del usuario.

        Returns:
            AdminUser | None: Usuario si existe; None si no.
        """
        ...

    def has_permission(self, user: AdminUser, action: str) -> bool:
        """Valida si un usuario tiene permiso para ejecutar una acción.

        Args:
            user (AdminUser): Usuario autenticado.
            action (str): Acción a validar (crear, editar, publicar,
                archivar, leer, eliminar).

        Returns:
            bool: True si el usuario tiene permiso para la acción.
        """
        ...

    def is_active(self, user: AdminUser) -> bool:
        """Indica si el usuario está activo y puede acceder al panel.

        Args:
            user (AdminUser): Usuario a verificar.

        Returns:
            bool: True si el usuario está activo.
        """
        ...
