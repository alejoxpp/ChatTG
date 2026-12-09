"""Pruebas unitarias para el adaptador de autenticación por API key."""

import pytest

from app.core.config import get_settings
from app.domain.entities.admin import AdminUser
from app.infrastructure.security.api_key_auth import ApiKeyAuthAdapter


@pytest.fixture
def auth_adapter():
    return ApiKeyAuthAdapter()


class TestApiKeyAuthAdapter:
    """Pruebas para ApiKeyAuthAdapter."""

    def test_authenticate_con_valor_dev(self, auth_adapter):
        """La API key por defecto en desarrollo debe autenticar."""
        configured_key = get_settings().admin_api_key.get_secret_value()
        session = auth_adapter.authenticate(configured_key)
        assert session is not None
        assert session.user.rol == "admin"
        assert session.user.activo is True

    def test_authenticate_con_valor_incorrecto(self, auth_adapter):
        """Una API key incorrecta debe retornar None."""
        session = auth_adapter.authenticate("wrong-key")
        assert session is None

    def test_authenticate_sin_valor(self, auth_adapter):
        """Una API key vacía debe retornar None."""
        session = auth_adapter.authenticate("")
        assert session is None

    def test_has_permission_admin(self, auth_adapter):
        """El rol admin tiene todos los permisos."""
        user = AdminUser(id=1, email="admin@test.local", rol="admin", activo=True)
        for accion in [
            "crear",
            "editar",
            "publicar",
            "archivar",
            "restaurar",
            "leer",
            "eliminar",
            "importar",
        ]:
            assert auth_adapter.has_permission(user, accion) is True

    def test_has_permission_editor(self, auth_adapter):
        """El rol editor puede crear, editar, publicar, archivar, restaurar y leer."""
        user = AdminUser(id=2, email="editor@test.local", rol="editor", activo=True)
        for accion in ["crear", "editar", "publicar", "archivar", "restaurar", "leer"]:
            assert auth_adapter.has_permission(user, accion) is True
        assert auth_adapter.has_permission(user, "eliminar") is False
        assert auth_adapter.has_permission(user, "importar") is False

    def test_has_permission_solo_lectura(self, auth_adapter):
        """El rol solo_lectura solo puede leer."""
        user = AdminUser(id=3, email="lector@test.local", rol="solo_lectura", activo=True)
        assert auth_adapter.has_permission(user, "leer") is True
        assert auth_adapter.has_permission(user, "crear") is False
        assert auth_adapter.has_permission(user, "editar") is False

    def test_has_permission_usuario_inactivo(self, auth_adapter):
        """Un usuario inactivo no tiene permisos."""
        user = AdminUser(id=4, email="inactivo@test.local", rol="admin", activo=False)
        assert auth_adapter.has_permission(user, "leer") is False

    def test_is_active(self, auth_adapter):
        """is_active retorna el valor del campo activo."""
        user_activo = AdminUser(id=1, email="a@test.local", rol="admin", activo=True)
        user_inactivo = AdminUser(id=2, email="b@test.local", rol="admin", activo=False)
        assert auth_adapter.is_active(user_activo) is True
        assert auth_adapter.is_active(user_inactivo) is False
